# Demo repositories

| Folder | What it shows | Suggested bug report |
|---|---|---|
| `shop/` | The example from the specification: 2 functions, one fails. | The total shown to the customer is always one too low. |
| `library/` | A 7-module package (~35 functions). The faulty function (`days_between`) shares **no word** with the report - it is found because the matching `late_fee` *calls* it. | Readers are undercharged for late returns of library books - the penalty is always a little short. |

Run from the project root:

    python -m causelyx fix demo/library --bug-file demo/library/BUG_REPORT.txt --sandbox
