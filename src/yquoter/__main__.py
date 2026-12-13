# yquoter/__main__.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Allow running Yquoter CLI via ``python -m yquoter``."""

from yquoter.interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
