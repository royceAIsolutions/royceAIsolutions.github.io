#!/usr/bin/env python3
"""Stream the 2.1 GB DonorsChoose Projects.csv into a compact modelling frame.

Output: data/dc_cc0/dc_projects_small.csv with one row per project.
"""
import os, sys, time
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "data", "dc_cc0", "Projects.csv")
SCH = os.path.join(HERE, "data", "dc_cc0", "Schools.csv")
OUT = os.path.join(HERE, "data", "dc_cc0", "dc_projects_small.csv")

schools = pd.read_csv(SCH, usecols=["School ID", "School Metro Type",
                                    "School Percentage Free Lunch", "School State"])
schools = schools.drop_duplicates("School ID")
print("schools", len(schools))

use = ["Project ID", "School ID", "Teacher Project Posted Sequence", "Project Type",
       "Project Title", "Project Essay", "Project Subject Category Tree",
       "Project Subject Subcategory Tree", "Project Grade Level Category",
       "Project Resource Category", "Project Cost", "Project Posted Date",
       "Project Current Status"]
first = True
n = 0
t0 = time.time()
for ch in pd.read_csv(SRC, usecols=use, dtype=str, chunksize=40000):
    ch["title_words"] = ch["Project Title"].fillna("").str.split().str.len()
    ch["essay_chars"] = ch["Project Essay"].fillna("").str.len()
    ch = ch.drop(columns=["Project Title", "Project Essay"])
    ch = ch.rename(columns={
        "Teacher Project Posted Sequence": "teacher_seq",
        "Project Type": "ptype",
        "Project Subject Category Tree": "cat",
        "Project Subject Subcategory Tree": "subcat",
        "Project Grade Level Category": "grade",
        "Project Resource Category": "res",
        "Project Cost": "cost_raw",
        "Project Posted Date": "posted",
        "Project Current Status": "status",
        "Project ID": "pid", "School ID": "sid"})
    ch["cost"] = pd.to_numeric(ch["cost_raw"].str.replace("[$,]", "", regex=True), errors="coerce")
    ch = ch.drop(columns=["cost_raw"])
    ch = ch.merge(schools, left_on="sid", right_on="School ID", how="left").drop(columns=["School ID"])
    ch.to_csv(OUT, mode="a", header=first, index=False)
    first = False
    n += len(ch)
    print(f"{n:,} rows  {time.time()-t0:.0f}s", flush=True)
print("wrote", OUT, n)
