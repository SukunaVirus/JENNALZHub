# Contributing

Thanks for your interest in JENNALZHub.

Please keep pull requests focused and avoid broad refactors of `src/win_hub.py` unless discussed first in an issue. Include reproducible steps, Windows version, controller model, display connection, and relevant redacted logs when reporting bugs.

Never attach real `jennalz_feishin.json` or `winhub_config.json` files, passwords, API keys, private server addresses, or unredacted logs. Use the example config templates in `config_templates/` instead.

Build and validate on Windows 10/11 x64 using Python 3.12 or 3.13 x64 before submitting packaging changes. Test both a fresh install and an upgrade over an existing user configuration.
