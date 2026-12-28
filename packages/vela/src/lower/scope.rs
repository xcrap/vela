// Nested blocks cannot shadow live bindings or consume outer ownership.
// Record a name's declaration depth once. A temporary loop loan replaces
// only its binding and is restored by the loop before leaving the block.
use super::{Binding, HashMap};
use std::collections::hash_map::Entry;

#[derive(Default)]
pub(super) struct Scope {
    slots: HashMap<String, (usize, Binding)>,
    depth: usize,
}

impl Scope {
    pub(super) fn enter(&mut self) -> usize {
        self.depth += 1;
        self.slots.len()
    }

    pub(super) fn leave(&mut self, outer_len: usize) {
        let depth = self.depth;
        if self.slots.len() != outer_len {
            self.slots.retain(|_, (level, _)| *level < depth);
            debug_assert_eq!(self.slots.len(), outer_len);
        }
        self.depth -= 1;
    }

    pub(super) fn contains_key(&self, name: &str) -> bool {
        self.slots.contains_key(name)
    }

    pub(super) fn get(&self, name: &str) -> Option<&Binding> {
        self.slots.get(name).map(|(_, binding)| binding)
    }

    pub(super) fn insert(&mut self, name: String, binding: Binding) -> Option<Binding> {
        match self.slots.entry(name) {
            Entry::Vacant(slot) => {
                slot.insert((self.depth, binding));
                None
            }
            Entry::Occupied(mut slot) => Some(std::mem::replace(&mut slot.get_mut().1, binding)),
        }
    }

    pub(super) fn remove(&mut self, name: &str) {
        let (level, _) = self.slots.remove(name).expect("loop variable");
        debug_assert_eq!(level, self.depth);
    }
}
