# CBAuctionQueueBot

## Git

- The owner allows pushing straight to `main` in this repo, without asking each time. Push fast-forward only; if `main` has commits you do not have, stop and tell the owner instead of forcing.
- Test before pushing: `python -m scripts.simulate_generation` must still run, and anything that changes queue or party logic should be compared against the previous output.
- Never commit `.env` or `data/*.db` (both are in `.gitignore`). The live data is only the `auction.db` file on the machine that runs the bot.
- Deleting branches and anything else outside pushing to `main` still needs the owner's say-so.
