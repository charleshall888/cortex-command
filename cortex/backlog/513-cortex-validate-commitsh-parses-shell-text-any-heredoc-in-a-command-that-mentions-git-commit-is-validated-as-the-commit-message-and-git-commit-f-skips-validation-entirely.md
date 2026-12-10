---
schema_version: "1"
uuid: e9e31801-2995-4ab3-80c0-a46a52f5ab14
title: 'cortex-validate-commit.sh parses shell text: any heredoc in a command that mentions git commit is validated as the commit message, and git commit -F skips validation entirely'
status: complete
priority: medium
type: bug
created: 2026-09-21
updated: 2026-12-10
tags: ['hooks', 'commit-validation']
blocked-by: []
blocks: []
---
Seen 2026-09-21 in wild-light, about five times in one session. The PreToolUse hook cortex-core/hooks/cortex-validate-commit.sh matches *git commit* anywhere in the Bash command, then extract_message() takes the FIRST heredoc in the whole command as the message. A command like: cat >> ticket.md <<'EOF' ...note... EOF && git commit -F msg.txt is rejected ('Subject must start with a capital letter', 'Body must be separated from subject') because the ticket note is validated, not the commit message. The whole Bash call is blocked, so the ticket edit in the same call never runs either. The -m regex has the same flaw: it matches the first -m anywhere in the command. SECOND HOLE: git commit -F <file> (and --file) extracts no message, so exit 0 and nothing is validated. FIX OPTIONS: (a) scope extraction to the git commit segment only: the heredoc must be the argument of that commit's -m, e.g. -m "$(cat <<'EOF'; (b) for -F/--file, read the file and validate it; (c) better long-term: validate in a git commit-msg hook (installed via pre-commit's commit-msg stage), which sees the final message whatever the shell form, and keep the PreToolUse hook only as an early hint. Repro: any command containing a heredoc whose first line is lowercase plus a later git commit.
