#!/usr/bin/env bash
# Reproduction commands for the example run (values copied from config.yaml).
python train.py --config config.yaml --batch_size 128 --lr 0.0003 --epochs 50 --seed 42
python evaluate.py --checkpoint outputs/best.pt --split test --batch_size 256
