#!/bin/bash
pkill -f run_osg.py || true
pkill -f cyber_launch || true
pkill -f dreamview || true
pkill -f mainboard || true

# clear logs to save disk space
rm -f /apollo/data/log/*
rm -f /apollo/data/core/*
rm -f /apollo/nohup.out

ps -ef | grep run_osg.py | grep -v 'grep' | awk '{print $2}' | xargs -r kill -9
