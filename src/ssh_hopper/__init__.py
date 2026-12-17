# Copyright 2022-2026 SitePoint Pty Ltd.
#
# This file is part of ssh-hopper, licensed under the GNU General Public
# License, version 3 or (at your option) any later version.  See COPYING.

"""ssh-hopper: SSH client configuration for cloud instances"""

__version__ = "0.0.4"

from ssh_hopper.addendum_config import AddendumConfig
from ssh_hopper.ec2_instance import EC2Instance

__all__ = ["AddendumConfig", "EC2Instance", "__version__"]
