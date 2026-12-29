// Nested blocks cannot shadow live bindings or consume outer ownership.
// Record a name's declaration depth once. A temporary loop loan replaces
// only its binding and is restored by the loop before leaving the block.
#[cfg(vela_bootstrap)]
use super::expr_stage::Names;
use super::{loans, Binding, HashMap};
use std::collections::hash_map::Entry;

#[derive(Default)]
pub(super) struct Scope {
    slots: HashMap<String, (usize, Binding)>,
    depth: usize,
    // Earlier contents of each changed slot. Only error recovery keeps them,
    // to undo a failed statement without copying every name for each one.
    log: Option<Vec<(String, Option<(usize, Binding)>)>>,
    // The same bindings as words that Vela can read.
    #[cfg(vela_bootstrap)]
    pub(super) names: Names,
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
                #[cfg(not(vela_bootstrap))]
                let ending = self.slots.iter().filter(|(_, (level, _))| *level >= depth);
                // Newest first, so that undo declares them in their old order.
                #[cfg(vela_bootstrap)]
                let ending = self.names.newest(self.slots.len() - outer_len).map(|name| (name, &self.slots[name]));
                log.extend(ending.map(|(name, slot)| (name.to_owned(), Some(slot.clone()))));
            }
            self.slots.retain(|_, (level, _)| *level < depth);
            debug_assert_eq!(self.slots.len(), outer_len);
            #[cfg(vela_bootstrap)]
            self.names.truncate(outer_len);
            #[cfg(vela_bootstrap)]
            debug_assert_eq!(self.names.len(), outer_len);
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

    // The slot already records the declaring block and current loan.
    // Undoing a statement restores both without a second owner table.
    pub(super) fn can_move(&self, name: &str) -> bool {
        self.slots.get(name).is_some_and(|(level, binding)| {
            loans::can_move(binding, *level, self.depth)
        })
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
                #[cfg(vela_bootstrap)]
                self.names.bind(slot.key(), &binding);
                slot.insert((self.depth, binding));
                None
            }
            Entry::Occupied(mut slot) => {
                #[cfg(vela_bootstrap)]
                self.names.rebind(slot.key(), &binding);
                Some(std::mem::replace(&mut slot.get_mut().1, binding))
            }
        }
    }

    pub(super) fn remove(&mut self, name: &str) {
        let (level, binding) = self.slots.remove(name).expect("loop variable");
        debug_assert_eq!(level, self.depth);
        // Its body has left, so the variable is the newest name again.
        #[cfg(vela_bootstrap)]
        self.names.truncate(self.slots.len());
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
            #[cfg(vela_bootstrap)]
            self.names.restore(&name, slot.as_ref().map(|(_, binding)| binding));
            match slot {
                Some(slot) => self.slots.insert(name, slot),
                None => self.slots.remove(&name),
            };
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::{Reg, Ty};

    #[test]
    fn a_failed_statement_leaves_no_trace() {
        let mut vars = Scope::default();
        let data = Binding::Buffer(Ty::Bytes, Reg(0), Reg(1), true);
        vars.insert("arg".into(), data.clone());
        assert!(!vars.can_move("arg"));
        let outer = vars.enter();
        vars.insert("a".into(), data.clone());
        assert!(vars.can_move("a") && !vars.can_move("arg"));
        let names = vars.mark();
        vars.insert("a".into(), Binding::Moved);
        vars.insert("b".into(), data);
        assert!(vars.can_move("b") && !vars.can_move("a"));
        // The error leaves two blocks open, after one that ended.
        for name in ["c", "d"] {
            let outer = vars.enter();
            assert!(!vars.can_move("b"));
            vars.insert(name.into(), Binding::Unknown);
            if name == "c" {
                vars.leave(outer);
                assert!(vars.can_move("b"));
            }
        }
        vars.enter();
        vars.insert("e".into(), Binding::Unknown);
        vars.remove("e");
        vars.undo(names);
        assert_eq!((vars.names().count(), vars.depth), (2, 1));
        assert!(vars.can_move("a") && !vars.contains_key("b"));
        vars.leave(outer);
        assert!(!vars.can_move("a") && !vars.can_move("arg"));
    }
}
