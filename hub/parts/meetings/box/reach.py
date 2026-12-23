"""Where the browser of a meeting may connect to: the hosts and networks each service names for firewalls, and nothing else. Every kind of
request goes through this one door, so no frame, picture or socket of a page gets around it. A name that is refused stands in the log once, since a service
that begins to use another one then needs a line here.

    Meet    support.google.com/a/answer/1279090
    Zoom    assets.zoom.us/docs/ipranges/ZoomMeetings.txt
    Teams   endpoints.office.com/endpoints/worldwide, the areas Skype and Common
"""

import ipaddress
import logging

try:
    from .outside import Refused, WayOut, literal
except ImportError:
    from ...browser.box.outside import Refused, WayOut, literal

log = logging.getLogger("diablo.meeting")

NAMES = {
    "meet": """meet.google.com .meet.google.com meetings.googleapis.com hangouts.googleapis.com www.googleapis.com fonts.googleapis.com apis.google.com clients6.google.com .clients6.google.com
        play.google.com www.google.com www.gstatic.com ssl.gstatic.com fonts.gstatic.com .googleusercontent.com meet.turns.goog workspace.turns.goog""",
    "zoom": "zoom.us .zoom.us zoom.com .zoom.com",
    "teams": """teams.microsoft.com .teams.microsoft.com teams.live.com .teams.live.com teams.cloud.microsoft .teams.cloud.microsoft .skype.com .lync.com .office.net .office.com .static.microsoft
        .usercontent.microsoft .events.data.microsoft.com .msauth.net .msftauth.net login.microsoftonline.com login.microsoft.com login.live.com""",
    "example": "meet.example.com turn.example.com",
}
NETWORKS = {
    "meet": "74.125.247.128/32 74.125.250.0/24 142.250.82.0/24 2001:4860:4864:4:8000::/128 2001:4860:4864:5::/64 2001:4860:4864:6::/64",
    "zoom": """3.7.35.0/25 3.235.82.0/23 3.235.96.26/31 3.235.96.158/31 15.220.80.0/24 15.220.81.0/25 18.254.23.128/25 18.254.61.0/25 20.203.158.80/28 20.203.190.192/26 52.61.100.128/25
        64.211.144.0/24 64.224.32.0/19 69.174.110.0/23 101.36.167.0/24 101.36.170.0/23 103.122.166.0/23 111.33.115.0/25 111.33.181.0/25 115.110.154.192/26 115.114.56.192/26 115.114.115.0/26
        115.114.131.0/26 121.244.146.0/27 134.224.0.0/16 137.66.128.0/17 144.195.0.0/16 147.124.96.0/19 149.137.0.0/17 156.45.0.0/17 159.124.0.0/16 160.1.56.128/25 161.199.136.0/22
        162.12.232.0/22 162.255.36.0/22 166.108.64.0/18 168.140.0.0/17 170.114.0.0/16 173.231.80.0/20 192.204.12.0/23 198.251.128.0/17 203.200.219.128/27 204.80.104.0/21 206.247.0.0/16
        221.122.63.0/24 221.122.64.0/24 221.122.88.64/27 221.122.88.128/25 221.122.89.128/25 221.123.139.192/27""",
    "teams": """52.112.0.0/14 52.122.0.0/15 2603:1027::/48 2603:1037::/48 2603:1047::/48 2603:1057::/48 2603:1063::/38 2620:1ec:6::/48 2620:1ec:40::/42""",
    "example": "",
}
NAMED_MOST = 50


def reaches(service, host):
    """Whether this host belongs to the service. A name that begins with a dot stands for all below it."""
    if literal(host):
        address = ipaddress.ip_address(host.partition("%")[0])
        return any(address in ipaddress.ip_network(each) for each in NETWORKS.get(service, "").split())
    return any(host == each or each.startswith(".") and host.endswith(each) for each in NAMES.get(service, "").split())


class Door(WayOut):
    """The way out of one meeting. Until `service` is set it leads nowhere."""

    service = ""

    def __init__(self, *details, **more):
        super().__init__(*details, **more)
        self.refused = set()

    async def address(self, host, port):
        name = host.strip("[]").rstrip(".").lower()
        if not reaches(self.service, name):
            if self.service and name not in self.refused and len(self.refused) < NAMED_MOST:
                self.refused.add(name)
                log.info("refused a host that is not one of the service: %s", name[:200])
            raise Refused(host)
        return await super().address(host, port)
