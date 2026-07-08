#!/bin/bash

cd /apollo/modules/apollo-bridge

# Copy map files to /apollo/modules/map/data
cp -r map/. /apollo/modules/map/data

# Install requirements
pip3 install -r requirements.txt

# Set environment variables
mkdir -p /apollo/modules/apollo-bridge/carla_api
if [ -f ~/.bashrc ] && ! grep -q 'export PYTHONPATH=$PYTHONPATH:/apollo/cyber' ~/.bashrc; then
    echo 'export PYTHONPATH=$PYTHONPATH:/apollo/cyber' >> ~/.bashrc
    echo 'export PYTHONPATH=$PYTHONPATH:/apollo/cyber/python' >> ~/.bashrc
    echo 'export PYTHONPATH=$PYTHONPATH:/apollo' >> ~/.bashrc
    echo 'export PYTHONPATH=$PYTHONPATH:/apollo/modules' >> ~/.bashrc
    echo 'export PYTHONPATH=$PYTHONPATH:/apollo/modules/apollo-bridge' >> ~/.bashrc
    echo 'CARLA_EGG=$(find /apollo/modules/apollo-bridge/carla_api -maxdepth 1 -name "carla-*.egg" 2>/dev/null | sort | tail -n 1)' >> ~/.bashrc
    echo 'if [ -n "$CARLA_EGG" ]; then export PYTHONPATH=$PYTHONPATH:$CARLA_EGG; fi' >> ~/.bashrc
    echo 'export PYTHONPATH=$PYTHONPATH:/apollo/bazel-bin' >> ~/.bashrc
fi
source ~/.bashrc

