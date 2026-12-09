#!/usr/bin/env python3
"""Run the actual three-human desktop UI and server integration scenario."""
from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'scripts'))
from record_demo_v05 import run


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--preview',action='store_true',
                        help='Use current web sources with the debug host, explicitly labelled as preview')
    arguments=parser.parse_args()
    run(record=False,preview=arguments.preview)
