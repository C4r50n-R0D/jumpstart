---
name: payroll-prep
description: Check timesheets before payroll and list what needs fixing, such as missing hours, duplicates and possible overtime. Use when payroll is coming up or someone asks whether timesheets are ready. It never runs payroll.
---

# Prepare payroll

This needs MyJumpStart's own tools, such as `status`. If they aren't available, say so instead of guessing: they run on the person's computer, in the Claude desktop extension, Claude Code or a Cowork task on that computer, not in a web or phone chat. The plugin also needs uv installed.

1. Ask for the pay period if it isn't clear. `payroll/staff.csv` (name, type, expected_hours) and `payroll/timesheets.csv` (name, date, hours) must cover it. Pay rates, bank details and Social Security numbers don't belong in these files.
2. Call `payroll_check`. For overtime, `timesheets.csv` should also hold the rest of any week that starts before or ends after the period.
3. List what must be fixed before payroll, then what to double-check, then total hours per person.
4. Draft a short message to each person whose timesheet needs a fix, for the manager to send.
5. Stop there. A person reviews the totals and submits payroll in their payroll system.

If they use a payroll provider with its own AI connector, use it in a separate chat and keep a person's approval on anything that pays someone. Overtime, classification and tax questions go to their accountant or payroll provider.
