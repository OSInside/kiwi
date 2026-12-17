#!/bin/bash
# Trigger AoE target discovery until the given AoE device exists.
# This script is called from the dracut initqueue on each loop and
# makes sure the discovery happens as soon as the network is up,
# independent of the network backend used in the initrd
aoe_device=$1

if [ -n "${aoe_device}" ] && [ -e "${aoe_device}" ]; then
    # target device has been found, no further discovery needed
    exit 0
fi

if [ -e /dev/etherd/discover ]; then
    # Any write to the discover device triggers an AoE discovery
    echo > /dev/etherd/discover
fi
exit 0
