// Nested blocks cannot shadow live bindings or consume outer ownership.
// Record a name's declaration depth once. A temporary loop loan replaces
// only its binding and is restored by the loop before leaving the block.
use super::{Binding, HashMap, HashSet};
use std::collections::hash_map::Entry;

#[derive(Default)]
pub(super) struct Scope {
    slots: HashMap<String, (usize, Binding)>,
    depth: usize,
    // Earlier contents of each changed slot. Only error recovery keeps them,
    // to undo a failed statement without copying every name for each one.
    log: Option<Vec<(String, Option<(usize, Binding)>)>>,
}

impl Scope {
    pub(super) fn enter(&mut self) -> usize {
        self.depth += 1;
        self.slots.len()
    }

    pub(super) fn leave(&mut self, outer_len: usize) {
        let depth = self.depth;
        if self.slots.len() != outer_len {
            if let Some(log) = &mut self.log {
                let ending = self.slots.iter().filter(|(_, (level, _))| *level >= depth);
                log.extend(ending.map(|(name, slot)| (name.clone(), Some(slot.clone()))));
            }
            self.slots.retain(|_, (level, _)| *level < depth);
            debug_assert_eq!(self.slots.len(), outer_len);
        }
        self.depth -= 1;
    }

    pub(super) fn contains_key(&self, name: &str) -> bool {
        self.slots.contains_key(name)
    }

    pub(super) fn names(&self) -> impl Iterator<Item = &String> {
        self.slots.keys()
    }

    pub(super) fn get(&self, name: &str) -> Option<&Binding> {
        self.slots.get(name).map(|(_, binding)| binding)
    }

    pub(super) fn bindings(&self) -> impl Iterator<Item = (&str, &Binding)> {
        self.slots.iter().map(|(name, (_, binding))| (name.as_str(), binding))
    }

    pub(super) fn insert(&mut self, name: String, binding: Binding) -> Option<Binding> {
        if let Some(log) = &mut self.log {
            log.push((name.clone(), self.slots.get(&name).cloned()));
        }
        match self.slots.entry(name) {
            Entry::Vacant(slot) => {
                slot.insert((self.depth, binding));
                None
            }
            Entry::Occupied(mut slot) => Some(std::mem::replace(&mut slot.get_mut().1, binding)),
        }
    }

    pub(super) fn remove(&mut self, name: &str) {
        let (level, binding) = self.slots.remove(name).expect("loop variable");
        debug_assert_eq!(level, self.depth);
        if let Some(log) = &mut self.log {
            log.push((name.into(), Some((level, binding))));
        }
    }

    pub(super) fn mark(&mut self) -> (usize, usize) {
        (self.log.get_or_insert_default().len(), self.depth)
    }

    pub(super) fn undo(&mut self, (len, depth): (usize, usize)) {
        self.depth = depth;
        for (name, slot) in self.log.iter_mut().flat_map(|log| log.drain(len..).rev()) {
            match slot {
                Some(slot) => self.slots.insert(name, slot),
                None => self.slots.remove(&name),
            };
        }
    }
}

// Buffers that the current block owns and may transfer.
#[derive(Default)]
pub(super) struct Owners {
    names: HashSet<String>,
    log: Option<Vec<(String, bool)>>,
}

impl Owners {
    // A nested block starts with none of them.
    pub(super) fn enter(&mut self) -> Self {
        let log = self.log.as_ref().map(|_| Vec::new());
        std::mem::replace(self, Self { names: HashSet::new(), log })
    }

    pub(super) fn contains(&self, name: &str) -> bool {
        self.names.contains(name)
    }

    pub(super) fn insert(&mut self, name: String) {
        if let Some(log) = &mut self.log {
            log.push((name.clone(), self.names.contains(&name)));
        }
        self.names.insert(name);
    }

    pub(super) fn remove(&mut self, name: &str) -> bool {
        let owned = self.names.remove(name);
        if let Some(log) = self.log.as_mut().filter(|_| owned) {
            log.push((name.into(), true));
        }
        owned
    }

    pub(super) fn mark(&mut self) -> usize {
        self.log.get_or_insert_default().len()
    }

    pub(super) fn undo(&mut self, len: usize) {
        for (name, owned) in self.log.iter_mut().flat_map(|log| log.drain(len..).rev()) {
            if owned {
                self.names.insert(name);
            } else {
                self.names.remove(&name);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_failed_statement_leaves_no_trace() {
        let (mut vars, mut owners) = (Scope::default(), Owners::default());
        vars.insert("a".into(), Binding::Unknown);
        owners.insert("a".into());
        let (names, owned) = (vars.mark(), owners.mark());
        assert!(owners.remove("a"));
        vars.insert("a".into(), Binding::Moved);
        vars.insert("b".into(), Binding::Unknown);
        owners.insert("b".into());
        // The error leaves two blocks open, after one that ended.
        for name in ["c", "d"] {
            let outer = vars.enter();
            vars.insert(name.into(), Binding::Unknown);
            if name == "c" {
                vars.leave(outer);
            }
        }
        vars.enter();
        vars.insert("e".into(), Binding::Unknown);
        vars.remove("e");
        vars.undo(names);
        owners.undo(owned);
        assert!(matches!(vars.get("a"), Some(Binding::Unknown)));
        assert_eq!((vars.names().count(), vars.depth), (1, 0));
        assert!(owners.contains("a") && !owners.contains("b"));
    }
}
