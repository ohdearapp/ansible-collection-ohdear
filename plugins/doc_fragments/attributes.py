# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations


class ModuleDocFragment(object):
    # Every module in this collection is in the "all" action group of meta/runtime.yml.
    DOCUMENTATION = r"""
attributes:
  action_group:
    description: Use C(group/ohdearapp.ohdear.all) in C(module_defaults) to set defaults for this module.
    support: full
    membership:
      - ohdearapp.ohdear.all
  check_mode:
    description: Can run in C(check_mode) and return changed status prediction without modifying target.
"""

    # For a module that changes things in Oh Dear.
    ACTIONABLE = r"""
attributes:
  check_mode:
    support: full
  diff_mode:
    description: Will return details on what has changed (or possibly needs changing in C(check_mode)), when in diff mode.
    support: full
"""

    # For a module that only reads from Oh Dear.
    INFO_MODULE = r"""
attributes:
  check_mode:
    support: full
    details:
      - This action does not modify state.
  diff_mode:
    description: Will return details on what has changed (or possibly needs changing in C(check_mode)), when in diff mode.
    support: N/A
    details:
      - This action does not modify state.
"""
