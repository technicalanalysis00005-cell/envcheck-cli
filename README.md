# envcheck-cli

A lightweight CLI tool to validate your `.env` files against a `.env.example` template. Quickly find missing, extra, and empty environment variables before deploying.

## Features

- **Missing detection** — find variables defined in `.env.example` but absent in `.env`
- **Extra detection** — spot variables in `.env` not declared in `.env.example`
- **Empty detection** — catch variables that are defined but have no value
- **Type hints** — optional type annotations in comments (`# type:string`, `# type:number`, `# type:url`)
- **Exit codes** — CI-friendly: exits non-zero when validation fails
- **Zero dependencies** — pure Python 3.7+, no pip install needed

## Installation

```bash
git clone https://github.com/technicalanalysis00005-cell/envcheck-cli.git
cd envcheck-cli
chmod +x envcheck.py
# Optional: add to PATH
ln -s $(pwd)/envcheck.py /usr/local/bin/envcheck
```

## Usage

```bash
# Basic check (looks for .env.example and .env in current directory)
python envcheck.py

# Specify files explicitly
python envcheck.py --example .env.production.example --env .env.production

# Strict mode (warnings become errors)
python envcheck.py --strict

# JSON output for CI pipelines
python envcheck.py --json

# Show only errors, no warnings
python envcheck.py --errors-only
```

## Example

Given `.env.example`:
```
# type:string
DATABASE_URL=postgres://localhost/mydb
# type:string
API_KEY=
# type:number
PORT=8080
# type:url
REDIS_URL=redis://localhost:6379
```

And `.env`:
```
DATABASE_URL=postgres://prod-server/mydb
PORT=not-a-number
REDIS_URL=
```

Running `envcheck.py` outputs:
```
✗ MISSING: API_KEY (required, defined in .env.example)
✗ EMPTY: REDIS_URL (defined but has no value)
⚠ TYPE MISMATCH: PORT expected number, got "not-a-number"

Result: 1 error, 2 warnings
```

## Type Annotations

Add type hints as comments in your `.env.example`:

```bash
# type:string    — must be a non-empty string
# type:number    — must be numeric (int or float)
# type:url       — must start with http:// or https:// or redis:// etc.
# type:email     — must contain @ and a domain
# type:boolean   — must be true/false/1/0/yes/no
# type:ip        — must be a valid IPv4 address
# required       — variable must be present and non-empty
# optional       — variable can be missing (default behavior)
```

## CI Integration

```yaml
# GitHub Actions example
- name: Validate env
  run: python envcheck.py --strict --json
```

## License

MIT
