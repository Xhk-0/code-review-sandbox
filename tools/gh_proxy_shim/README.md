# gh proxy shim

Lightweight launchers that inject a process-scoped proxy for `gh` without
writing user-level or machine-level proxy environment variables.

## Install layout

```
<gh-install-dir>\
  gh-real.exe   (the official gh binary, renamed)
  gh            (bash script, used by Git Bash / MSYS)
  gh.cmd        (used by cmd.exe / PowerShell)
```

The shim sets `HTTPS_PROXY` / `HTTP_PROXY` to `GH_PROXY_URL`
(default `http://127.0.0.1:28090`) only for the spawned `gh` process and does
not override values that are already defined. Override the target with
`GH_PROXY_URL` when the local relay listens elsewhere.
