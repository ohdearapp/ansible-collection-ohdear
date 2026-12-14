# Copyright (c) Oh Dear
# Simplified BSD License (see LICENSES/BSD-2-Clause.txt or https://opensource.org/licenses/BSD-2-Clause)
# SPDX-License-Identifier: BSD-2-Clause

# This module util is private to the collection. It can change at any time.

from __future__ import annotations

# The User-Agent carries this version. It is a copy of the version in galaxy.yml, because
# galaxy.yml is not shipped to the hosts that run a module. A unit test checks that the
# two are the same.
COLLECTION_VERSION = "1.0.0"
