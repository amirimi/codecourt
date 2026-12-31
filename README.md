<div align="center">

# [CodeCourt](https://codecourt.org)

**AI writes the code. You still answer for it.**

Practice code review on real pull requests from projects like Requests, gRPC-Go and Kubernetes. Read the change, make your call, then see what happened to it.

</div>

## Demo

Start with [a Go change](https://codecourt.org/cases/prometheus-fresh-label-map), [a Python change](https://codecourt.org/cases/httpx-866-add-content-length-header-for-empty-bytestream), or [the full list](https://codecourt.org/journeys). Anyone can read a case. Sign in with Google or GitHub to submit your call and see the outcome.

![A Requests pull request open in CodeCourt, with the diff, a drawing of the code path and four possible calls](docs/assets/case-before-call.png)

## Why

Agents write more of the code we ship, and engineers approve more code they didn't write. When it breaks, an engineer still has to answer for it. Judging a change takes practice, and skimming and approving gives you very little. CodeCourt is a place to get that practice, on changes whose results are already known.

## How a case works

1. **Read the change.** You get the diff and the code around it, such as the caller, the tests or the library it depends on.
2. **Make your call.** Take the change, or keep the old code. Many cases also let you narrow the change or hold it until you know more. Nothing is graded.
3. **See what happened.** Some changes were reverted, some needed a fix, some were turned down, and some were fine. Each event links to its source and quotes it.
4. **Keep the lesson.** Every case ends with one thing to look for in your next review.

This is the same pull request after the call. Requests shipped it in May 2024 and reverted it in August 2025.

![The same pull request after the call, with a timeline of events and the issue that reported the bug quoted beside the diff](docs/assets/case-after-call.png)

## Quickstart

To run your own copy, you need Docker Engine 25 or newer with the Compose plugin.

```sh
git clone https://github.com/amirimi/codecourt.git
cd codecourt
docker compose up --build
```

Open <http://localhost:8000> once the containers are healthy. Every case is there to read. Submitting a call needs sign-in, which [CONTRIBUTING.md](CONTRIBUTING.md#sign-in-locally) shows how to set up. If port 8000 is taken, put `APP_PORT=8010` before the last command and open port 8010.

## Notes

- **Cases:** Most are cut down from public pull requests to the part worth reviewing. A few use an invented service, and they say so.
- **New cases:** Follow them in the [Atom feed](https://codecourt.org/cases.atom).
- **Your data:** The [privacy page](https://codecourt.org/privacy) lists what CodeCourt keeps. You can download or delete it in Settings.
- **Contributing:** Tests, local development and the case format are in [CONTRIBUTING.md](CONTRIBUTING.md). Report a vulnerability as [SECURITY.md](SECURITY.md) describes.

## Author

CodeCourt is made and run by [Amir Karimi](https://amirkarimi.org).

## License

[MIT](LICENSE). Code copied into the cases keeps its own project's license, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
