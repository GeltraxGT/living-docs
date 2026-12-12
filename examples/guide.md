# textkit guide

A tiny library, documented with living examples. Every fenced block
marked `python example=<id>` is executed by Living Docs, and lines
starting with `# =>` declare the expected output. If the library
changes behaviour, `livingdocs check` flags the drift here instead of
letting the guide silently go stale.

Greet a user:

```python example=greet-basic
print(greet("Ada"))
# => Hello, Ada!
```

Turn a title into a URL slug:

```python example=slugify-basic
print(slugify("Living Docs Guide"))
# => living-docs-guide
```

Format a price:

```python example=total-price-basic
print(total_price(100))
# => 100.00
```

Shout a word:

```python example=shout-basic
print(shout("docs"))
# => DOCS
```

An example with no `# =>` lines only has to run without raising:

```python example=greet-runs
result = greet("Grace")
assert result.startswith("Hello")
```
