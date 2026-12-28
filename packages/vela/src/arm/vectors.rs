use super::*;

impl Asm<'_> {
    pub(super) fn vector_push(&mut self, ptr: Val, value: Val, stride: u64) {
        // The register allocator treats push as a call site. Both operands
        // survive a growth call, including when they are spilled to the stack.
        self.mov(0, ptr);
        line!(self, "    ldp x1, x2, [x0, #8]");
        line!(self, "    cmp x1, x2");
        line!(self, "    b.lo 1f");
        line!(self, "    mov x1, #{stride}");
        line!(self, "    mov x2, #1");
        line!(self, "    bl _vx_vector_reserve");
        self.mov(0, ptr);
        line!(self, "    ldr x1, [x0, #8]");
        line!(self, "1:  ldr x2, [x0]");
        let v = self.read(value, 3);
        if stride == 1 {
            line!(self, "    strb w{v}, [x2, x1]");
        } else {
            line!(self, "    str x{v}, [x2, x1, lsl #3]");
        }
        line!(self, "    add x1, x1, #1");
        line!(self, "    str x1, [x0, #8]");
    }

    pub(super) fn vector_pop(&mut self, r: R, ptr: Val, stride: u64) {
        let next = self.traps.len();
        let trap = *self.traps.entry("pop from empty vector").or_insert(next);
        let x = self.read(ptr, 0);
        let d = self.dst(r);
        line!(self, "    ldp x1, x2, [x{x}]");
        line!(self, "    cbnz x2, 1f");
        line!(self, "    b Ltrap{trap}");
        line!(self, "1:  sub x2, x2, #1");
        line!(self, "    str x2, [x{x}, #8]");
        if stride == 1 {
            line!(self, "    ldrb w{d}, [x1, x2]");
        } else {
            line!(self, "    ldr x{d}, [x1, x2, lsl #3]");
        }
        self.write(r, d);
    }
}
