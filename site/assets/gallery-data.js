const galleryFiles = [
  {
    "name": "pixels.vel",
    "title": "Pixel inversion",
    "code": "// The caller owns the bytes. Only this call can modify them.\nfn invert(mut pixels: u8[]) {\n    for mut pixel in pixels {\n        pixel = 255 - pixel\n    }\n}\n\nfn main() {\n    pixels = [0, 64, 128, 255]\n    invert(mut pixels)\n\n    for pixel in pixels {\n        print(pixel)\n    }\n}"
  },
  {
    "name": "labels.vel",
    "title": "Strings",
    "code": "fn main() {\n    names = stringVector()\n    push(mut names, \"Pico\")\n    push(mut names, \"Faial\")\n    push(mut names, \"São Jorge\")\n\n    ordered = stringVector(names)\n    sort(mut ordered)\n    print(joinText(ordered, \" · \"))\n    print(pop(mut names))\n}"
  },
  {
    "name": "maps.vel",
    "title": "Dictionaries",
    "code": "fn main() {\n    labels = dict(2)\n    counts = wordMap()\n    for i in 0..6 {\n        id = internKey(mut labels, \"group-\" + text(i % 2))\n        counts[id] = counts[id] + 1\n    }\n    for id in 0..labels.len {\n        print(keyAt(labels, id) + \" \" + text(counts[id]))\n    }\n}"
  },
  {
    "name": "vectors.vel",
    "title": "Vectors",
    "code": "fn digits(mut result: byteVector, n: u64) {\n    value = n\n    while value >= 10 {\n        push(mut result, value % 10)\n        value = value / 10\n    }\n    push(mut result, value)\n}\n\nfn main() {\n    reversed = byteVector()\n    digits(mut reversed, 2351)\n    ordered = vector(reversed.len)\n    while reversed.len > 0 {\n        push(mut ordered, pop(mut reversed))\n    }\n    for digit in ordered { print(digit) }\n}"
  },
  {
    "name": "closures.vel",
    "title": "Closures",
    "code": "struct Feed {\n    title: string\n    count: u64\n}\n\nfn dispatch(path: string, handler: scoped fn(string) -> Result<Feed>) -> Result<Feed> {\n    return handler(path)\n}\n\nfn feed(path: string, tenant: string, count: u64) -> Result<Feed> {\n    label = tenant + \" updates\"\n    return dispatch(path, fn[label, count](request) {\n        if request != \"/feed\" { return failure(\"missing route\") }\n        return success(Feed(label, count))\n    })\n}\n\nfn main() {\n    page = feed(\"/feed\", \"Pico\", 42)?\n    print(page.title)\n    print(page.count)\n    missing = feed(\"/other\", \"Pico\", 42)\n    print(missing.error)\n}"
  },
  {
    "name": "handlers.vel",
    "title": "Callbacks",
    "code": "fn greet(name: string) -> Result {\n    if name == \"\" { return failure(\"missing name\") }\n    return success(\"Hello, \" + name)\n}\n\nfn dispatch(handler: fn(string) -> Result, request: string) -> Result {\n    return handler(request)\n}\n\nfn main() {\n    print(dispatch(greet, \"Pico\")?)\n    missing = dispatch(greet, \"\")\n    print(missing.error)\n}"
  },
  {
    "name": "rows.vel",
    "title": "Byte vectors",
    "code": "fn collect(mut row: byteVector, textIn: string) {\n    push(mut row, textIn)\n}\n\nfn main() {\n    pending = byteVectors(2)\n    collect(mut pending[1], \"Pico\")\n    collect(mut pending[0], \"Faial\")\n    collect(mut pending[1], \"!\")\n    ready = byteVector()\n    swapRow(mut pending[1], mut ready)\n    print(ready.len)\n    print(ready[0])\n}"
  },
  {
    "name": "sieve.vel",
    "title": "Prime numbers",
    "code": "// Sieve of Eratosthenes. A byte is 1 when the number is composite.\nfn mark(mut composite: u8[]) {\n    p = 2\n    while p * p < composite.len {\n        if composite[p] == 0 {\n            multiple = p * p\n            while multiple < composite.len {\n                composite[multiple] = 1\n                multiple = multiple + p\n            }\n        }\n        p = p + 1\n    }\n}\n\nfn countPrimes(composite: u8[]) -> u64 {\n    count = 0\n    for n in 2..composite.len {\n        if composite[n] == 0 {\n            count = count + 1\n        }\n    }\n    return count\n}\n\nfn main() {\n    table = bytes(10_000)\n    mark(mut table)\n    print(\"Primes below 10,000\")\n    print(countPrimes(table))\n}"
  }
];
