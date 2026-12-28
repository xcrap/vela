# Vela for VS Code

The local extension highlights `.vel` files, including imports, qualified calls, struct fields, type annotations, UTF-8 string escapes and built-ins such as `heap`, `text` and `contains`. It also provides indentation, brackets, comment toggling and 18 snippets. It has no installation dependencies and runs no extension code.

## Try it locally

Run this command from the Vela checkout. It opens a VS Code extension development window.

```sh
code --extensionDevelopmentPath="$PWD/editors/vscode" "$PWD"
```

Open [examples/islands/main.vel](../../examples/islands/main.vel) and [places.vel](../../examples/islands/places.vel) in that window. The status bar should show **Vela**. The first file imports the second, constructs an island and prints its description. The second defines the struct and counts distinct UTF-8 bytes using a heap buffer.

## Snippets

Type a prefix and press **Ctrl+Space** to preview a completion. After inserting it, use **Tab** to move between editable fields.

| Prefix | Inserts |
| --- | --- |
| `main`, `fn`, `label` | Program entry, typed function or function returning a formatted string |
| `import`, `struct` | Sibling module import or record declaration |
| `text`, `contains`, `print` | Numeric formatting, substring check or output |
| `heap`, `move` | Zero-filled dynamic buffer or ownership transfer |
| `for`, `each`, `formut` | Exclusive range, byte iteration or in-place byte editing |
| `if` | Conditional block |
| `array`, `count` | Word array and dictionary counter |
| `read`, `result` | File input and error handling |

Highlighting is lexical. For type checking, ownership diagnostics and caller relationships, use the compiler from the project root.

```sh
./vela check examples/islands/main.vel
./vela map examples/islands/main.vel
```
