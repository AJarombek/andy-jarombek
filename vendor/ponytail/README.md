### Overview

Three skills from [ponytail](https://github.com/dietrichgebert/ponytail) (MIT, see [LICENSE](LICENSE)), copied from commit
`c01848810e995f356b91dfcf5d1d24fa8c5dda67` so cloud routines can read them. Locally they're installed globally in
`~/.claude/skills` with `npx skills add dietrichgebert/ponytail -g -a claude-code`.

| Skill | Used for |
|-------|----------|
| `ponytail` | The rules for writing the smallest complete change. |
| `ponytail-audit` | Auditing a whole repository for bugs, risks and code to delete, merge or split. |
| `ponytail-review` | Reviewing a change before its pull request opens. |

To update them, copy the same three `skills/<name>/SKILL.md` files from a newer commit and change the commit above.
