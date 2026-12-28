// Rank a register-resident FP loop by the length of the dependent chain,
// including consumers reached on subsequent iterations. Only order changes.
// Each node includes the complete divisor check, if any, before its divide.
use super::*;

struct Node {
    end: usize,
    dst: usize,
    inputs: Vec<usize>,
    latency: usize,
}

#[derive(Default)]
pub(super) struct Schedule(Vec<Node>);

impl Schedule {
    pub(super) fn record(&mut self, end: usize, op: Action, dst: usize, a: usize, b: usize) {
        // Relative costs for scheduling, independent of operand values.
        let latency = match op {
            Action::Root | Action::BroadcastDivide => 11,
            Action::Sum | Action::Read(_) => 4,
            Action::Zip => 2,
            _ => 3,
        };
        let inputs = if matches!(op, Action::Read(_)) {
            Vec::new()
        } else if a == b {
            vec![a]
        } else {
            vec![a, b]
        };
        self.0.push(Node {
            end,
            dst,
            inputs,
            latency,
        });
    }

    pub(super) fn order(&self, body: &str) -> Option<String> {
        let n = self.0.len();
        if self.0.last()?.end != body.len() || n > 512 {
            return None;
        }
        let mut out = String::with_capacity(body.len());
        for i in self.indices()? {
            let start = if i == 0 { 0 } else { self.0[i - 1].end };
            out.push_str(&body[start..self.0[i].end]);
        }
        Some(out)
    }

    #[cfg(not(vela_bootstrap))]
    fn indices(&self) -> Option<Vec<usize>> {
        let n = self.0.len();
        // Two additional trips are a cost model only. Every node and its
        // physical hazards stay on their original side of the loop branch.
        let mut writer = [None; 32];
        let mut readers: [Vec<usize>; 32] = std::array::from_fn(|_| Vec::new());
        let mut depends = vec![Vec::new(); 3 * n];
        for (i, node) in self.0.iter().cycle().take(3 * n).enumerate() {
            for &r in &node.inputs {
                if let Some(k) = writer[r] {
                    depends[i].push((k, true));
                }
            }
            // Serialize physical register reuse as well as data flow. A
            // write cannot pass an earlier read or write of the same lane.
            if let Some(k) = writer[node.dst] {
                depends[i].push((k, false));
            }
            for k in readers[node.dst].drain(..) {
                depends[i].push((k, false));
            }
            for &r in &node.inputs {
                readers[r].push(i);
            }
            writer[node.dst] = Some(i);
        }
        let mut rank = vec![0; 3 * n];
        for i in (0..3 * n).rev() {
            for &(k, data) in &depends[i] {
                let cost = if data { self.0[k % n].latency } else { 0 };
                rank[k] = rank[k].max(rank[i] + cost);
            }
        }
        let mut issued = vec![false; n];
        let mut out = Vec::with_capacity(n);
        for _ in 0..n {
            let i = (0..n)
                .filter(|&i| !issued[i] && depends[i].iter().all(|&(j, _)| issued[j]))
                .max_by_key(|&i| (rank[i], std::cmp::Reverse(i)))?;
            issued[i] = true;
            out.push(i);
        }
        Some(out)
    }

    #[cfg(vela_bootstrap)]
    fn indices(&self) -> Option<Vec<usize>> {
        extern "C" {
            #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_schedule")]
            fn vela_schedule(
                nodes: *mut usize,
                words: usize,
                writers: *mut usize,
                nw: usize,
                readers: *mut usize,
                nr: usize,
                order: *mut usize,
                n: usize,
            ) -> usize;
        }
        let n = self.0.len();
        let mut nodes = Vec::with_capacity(n * 4);
        for node in &self.0 {
            // Duplicate a single input. A load has no inputs.
            let a = node.inputs.first().copied().unwrap_or(32);
            let b = node.inputs.last().copied().unwrap_or(32);
            nodes.extend([node.dst, a, b, node.latency]);
        }
        let mut writers = [0; 32];
        let mut readers = [0; 32];
        let mut order = vec![0; n];
        // SAFETY: Each mutable slice is disjoint and passed as a pointer
        // and a count of AArch64 words. Vela retains no pointers.
        let count = unsafe {
            vela_schedule(
                nodes.as_mut_ptr(),
                nodes.len(),
                writers.as_mut_ptr(),
                writers.len(),
                readers.as_mut_ptr(),
                readers.len(),
                order.as_mut_ptr(),
                order.len(),
            )
        };
        // A missing or malformed permutation leaves the checked body intact.
        let mut seen = [false; 512];
        for &i in &order {
            if i >= n || seen[i] {
                return None;
            }
            seen[i] = true;
        }
        (count == n).then_some(order)
    }
}
