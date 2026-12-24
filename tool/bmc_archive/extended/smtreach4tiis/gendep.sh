#!/bin/bash
for f in *.cc ; do g++ -std=c++11 -MM $f ; done
