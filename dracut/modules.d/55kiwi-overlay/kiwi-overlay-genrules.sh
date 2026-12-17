#!/bin/bash

declare root=${root}

case "${root}" in
    block:/dev/etherd/*)
    # Once the aoe module created its discover device, queue the
    # AoE discovery job. The job is intentionally not --onetime,
    # it has to run on each initqueue loop until the network is
    # up and the AoE device appeared
    {
        printf 'SUBSYSTEM=="aoe", KERNEL=="discover", RUN+="/sbin/initqueue --settled --unique /sbin/kiwi-aoe-discover %s"\n' \
            "${root#block:}"
    } >> /etc/udev/rules.d/99-overlay-aoe-kiwi.rules
    wait_for_dev -n "${root#block:}"
    ;;
esac
