# Security

## Found a hole?

Don't open a public issue. Everyone reads those, including the people you don't want reading them.

Go to the [Security tab](https://github.com/gyunix/f0rg3/security/advisories/new) and report it there.
It stays private until there's a fix. Tell us:

- what's broken, and what someone could do with it;
- how to reproduce it, the shorter the better;
- the version, or the commit.

This is a small project maintained on free time. You'll get an answer, just not in five minutes.

## What gets fixed

The latest release and `main`. Older versions don't get patches, upgrade instead.

## Before you report

This is an example API to copy from, and some things are missing on purpose:

- **No authentication.** Anyone who can reach the API can read, change and delete items. Add auth
  before you put it anywhere near the internet.
- **No rate limiting, no TLS.** That's the job of whatever sits in front of it.
- **Swagger is on by default** when you run it from source. It's off in the image.

A way around something that *is* there (validation, error messages that leak, the image, the release
workflow)? That one we want to hear about.
