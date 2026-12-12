# Maintainer review guide

> 🌐 Language / Ngôn ngữ: **English** | [Tiếng Việt](MAINTAINERS.vi.md)

Maintainer: Đăng Khoa <i.am@dangkhoa.dev> ([GitHub](https://github.com/dangkhoa2016)).

## Change review

- Keep each code-focused commit cohesive and at most about 600 added/deleted lines. Long paired EN/VI documents may exceed this target when splitting harms readability.
- Preserve source attribution and verify test results against the revision actually tested.
- Add both language versions with reciprocal navigation and test local links.
- Validate CPU, PostgreSQL and source structure before updating the release branch. Use existing exact-revision GPU evidence; do not trigger GPU inference merely for documentation changes.
- Never commit credentials, raw private logs, model weights or unrelated files. Review [security](SECURITY.md) and [model licenses](../MODEL_LICENSE.md).

CircleCI is the automatic validation provider; the existing GitHub Actions workflow is manually dispatched. Review [contribution guidance](CONTRIBUTING.md), [support](SUPPORT.md), and the [documentation index](../docs/README.md).
