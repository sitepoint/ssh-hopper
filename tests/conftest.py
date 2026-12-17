# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""Fixtures shared by the tests"""

from collections.abc import Callable

import pytest
from fakes import FakeEC2Client

from ssh_hopper.ec2_instance import EC2Instance

UseEC2 = Callable[[FakeEC2Client], FakeEC2Client]


@pytest.fixture(name="use_ec2")
def fixture_use_ec2(monkeypatch: pytest.MonkeyPatch) -> UseEC2:
    """Return a function that makes ssh-hopper talk to a fake EC2 API"""

    def use(client: FakeEC2Client) -> FakeEC2Client:
        monkeypatch.setattr(
            EC2Instance, "ec2_connect", lambda *_args, **_kwargs: client
        )
        return client

    return use
