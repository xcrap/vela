"""Bounded type parsing, callback inputs, outputs and qualified record names."""


def sources():
    ordinary = ("u64", "u64[]", "i64", "f64", "f64[]", "bool", "u8[]", "Blob", "dict", "Result",
                "string", "vector", "byteVector", "stringVector", "vectors", "byteVectors",
                "wordMap", "Socket", "Reactor", "Map", "lib.Row", "scoped", "db.vector")
    for ty in ordinary:
        yield f"struct Item {{ value: {ty} }}"
        yield f"fn f(x: {ty}) -> Result<{ty}> {{}}"
        yield f"fn f(cb: scoped fn(mut {ty}, Row,) -> {ty}) {{}}"
    for ty in ("", "void", "u8", "u8[", "u64[", "u64[0]", "u64[][]", "f64[", "f64[][]", "Result<f64[]>", "u8[1]", "Result<",
               "Result<>", "Result<u64", "Result<Result", "Result<Result<u8[]>>",
               "Result<lib.>", "Result<dict", "Result<fn()>", "Result<lib.Row >",
               "Item.", "Item..", "Item.Row.Field", "lib.bool", "vector.Item",
               "scoped.View", "fn", "fn(", "fn()", "fn() ->", "fn() -> void",
               "fn() -> Result<lib.Row>", "fn(mut)", "fn(u64 bool)", "fn(fn())",
               "fn(u8[],mut X,)->bool", "fn() -> fn()", "scoped fn(", "scoped fn()",
               "scoped\nfn(mut u64[], byteVector) -> void", "fn(scoped fn())"):
        yield 'fn f(x: ' + ty
        yield 'fn f(x: ' + ty + ') {}'
        yield 'fn f() -> ' + ty + ' {}'
    yield "fn f(x: " + "Result<" * 2048 + "u64" + ">" * 2048 + ") {}"
