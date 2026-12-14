# Source repair evaluation: philosophy 1.2.0
Repair prompt 1.0.0, model claude-sonnet-5-5.

- Damaged words fixed: 51/51 (100.0%), target >= 98%
- Correct words changed: 0/1820 (0.00%), target < 0.5%
- Protected strings changed: 0
- Result: passed

| damage type | errors | fixed |
|---|---|---|
| case_flip | 4 | 4 |
| misread | 20 | 20 |
| run_together | 11 | 11 |
| stray_symbol | 16 | 16 |
