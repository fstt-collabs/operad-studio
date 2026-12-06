"""Classification and data preparation examples for local deliveries."""

from scripts.showcase.examples import Example
from scripts.showcase.graphs import csv_source, node, pipeline, wire

NAME = "Seed: Delivery analysis"
FILE_NAME = "deliveries.csv"
CSV = b"""distance_km,stops,load_kg,late
2,1,4,0
3,1,8,0
4,2,12,0
5,2,16,0
12,5,24,1
13,5,32,1
14,6,36,1
15,7,40,1
6,2,15,0
7,3,18,0
11,5,25,1
16,7,42,1
"""
