# Copyright (c) Oh Dear
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations


class ModuleDocFragment:
    # Documents api_token and api_url, which ohdear_argument_spec() in
    # plugins/module_utils/_api.py defines. Change both together. Each module documents
    # team_id itself, because the modules use it in different ways.
    DOCUMENTATION = r"""
options:
  api_token:
    description:
      - The Oh Dear API token. You can create one in Oh Dear under U(https://ohdear.app/user/api-tokens).
      - If not set, the module uses the E(OHDEAR_TOKEN) environment variable.
      - The module never writes the token to its output or to a log.
    type: str
  api_url:
    description:
      - The URL of the Oh Dear API.
      - If not set, the module uses the E(OHDEAR_API_URL) environment variable, and then V(https://ohdear.app).
    type: str
    default: https://ohdear.app
notes:
  - Set the connection options once for a play with O(api_token), O(api_url) and O(team_id) in
    C(module_defaults), using the action group C(group/ohdearapp.ohdear.all).
"""
