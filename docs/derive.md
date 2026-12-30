# Generate JSON readers and writers for records

`vela derive json` writes a sibling module with two functions. `encode` takes the original struct and returns a JSON string. `decode` takes a complete JSON document and returns a typed result. The command uses Python 3 and the selected Vela compiler's checked symbol map. Only Vela code runs in your program.

Save this declaration in `model.vel`.

```vela
struct User {
    name: string
    score: u64
    active: bool
    delta: i64
}
```

Generate the reader and writer beside it.

```sh
./vela derive json model.vel --record User -o user_json.vel
```

Use the new module in `main.vel` in the same directory.

```vela
import model
import user_json

fn main() {
    user = model.User("Pico", 42, true, -3)
    doc = user_json.encode(user)
    print(doc)
    copy = user_json.decode(doc)?
    print(copy.name)
}
```

Run `./vela run main.vel` to print the document and the name.

```text
{"name":"Pico","score":42,"active":true,"delta":-3}
Pico
```

## Choose JSON keys and omit empty strings

Keep the Vela fields unchanged when the JSON object uses different names. For example, generate a second module for an API that uses `display-name` for `name` and `points` for `score`.

```sh
./vela derive json model.vel --record User -o api_json.vel \
    --rename name=display-name --rename score=points --omit-empty name
```

With `import api_json`, calling `api_json.encode(model.User("", 42, true, -3))` produces `{"points":42,"active":true,"delta":-3}`. Decoding this object sets `name` to `""`. A nonempty name appears as `"display-name"` in the output.

- Repeat `--rename FIELD=KEY` to change the key used for both reading and writing. Keys must be nonempty, NUL-free UTF-8 strings and unique after all renames. The generator escapes the key for JSON. Quote the whole argument in your shell if it contains spaces.
- Repeat `--omit-empty FIELD` for string fields. A missing key defaults to `""`. An explicit `null`, number, boolean, array or object still fails. Other fields remain required, including strings whose value is empty.
- Both options take the original Vela field name. Unknown fields and duplicate uses of the same option on one field stop generation before the output is created.

## Input and errors

- Choose a struct declared in the input file by its unqualified name. Each field must be a `string`, `bool`, `u64` or `i64`. A different type stops generation and identifies the field.
- The writer keeps declaration order. By default, keys match field names and every field is required. The reader accepts any order. It validates the complete object with [`json.index`](../packages/vela-json/README.md), ignores extra fields and uses the last occurrence of a repeated key.
- Strings follow Vela's UTF-8 and [JSON escaping rules](../packages/vela-json/README.md). Escaped NUL is unsupported. Booleans must be JSON literals. Integers must fit the declared type and have no fraction or exponent. Unsigned fields reject a minus sign, including `-0`.
- `decode` returns `Result<model.User>` in the example. Propagate a failure with `?` or check `.ok` and read `.error` as in [typed results](typed-results.md).
- Both filenames must be valid module names ending in `.vel`. The command checks the generated source before creating the destination and refuses to overwrite an existing file or link. After a schema change, generate to a new name to review the differences or move the old module aside before running the command again.
