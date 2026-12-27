from cumplo_common.models import ChannelConfiguration, ChannelType, User

from cumplo_herald.ports import Channel

from .ifttt import IFTTT
from .webhook import Webhook
from .whatsapp import Whatsapp

CHANNELS_BY_TYPE: dict[ChannelType, type[Channel]] = {
    Whatsapp.type_: Whatsapp,
    Webhook.type_: Webhook,
    IFTTT.type_: IFTTT,
}


def build_channel(user: User, configuration: ChannelConfiguration) -> Channel:
    """Build the channel that a configuration describes."""
    return CHANNELS_BY_TYPE[configuration.type_](user, configuration)
