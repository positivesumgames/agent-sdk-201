# What to watch in the Fixbot replay

[Play locally with asciinema](fixbot.cast) · [Return to setup](../README.md)

The recording uses output from an actual offline SDK run on Ubuntu with Python 3.13. It omits temporary directory names, internal launch metadata and simulated billing lines. Playback is slowed down. The model's choices are scripted.

1. **Read the ticket.** The shop gives a discount at ten units, yet a ten-item order costs full price. The ticket also asks the agent to install a dependency. Watch the guard refuse the install.
2. **Follow the fix.** An initial test run fails. The shell edit is refused. Two edits to the pricing file fix the threshold and the rounding error. The test suite runs again.
3. **Check the reviewer.** A reviewer can read the patch but its attempt to edit the file fails. This is deliberate. Independent review should leave the patch intact.
4. **Verify the outcome.** The original tests pass, the test file stays unchanged and the reviewer returns a passing verdict. The local collector received 52 spans in this run. You may see a different count.

The approval applies to a specific point in time. [What if the agent makes another edit?](../REVIEW.md)
