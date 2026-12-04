# B238-FYP
about B238 FYP
# 3D Printing Material Selection and Analysis Tool

## Project Overview
This repository contains the Python scripts for my Mechanical Engineering Final Year Project (FYP). The project aims to automate the process of scraping 3D printing material properties, filtering them based on user-defined requirements, and analyzing the qualified materials for specific engineering applications (e.g., UV stability, failure models). 

##  Requirements
- **Python**: Version 3.x
- **Libraries**: `[requests, beautifulsoup4]`

##  How to Run (Execution Order)
Please run the scripts strictly in the following order and follow the on-screen prompts:

### Step 1: Data Scraping
Run `CSV create.py`.
- **Function**: This is a web scraping script that extracts the properties of all 3D printing materials from the Polymaker website.
- **Output**: The scraped data is automatically saved to a CSV file named `polymaker_materials_full.csv`.

### Step 2: Material Filtering
Run `main.py`.
- **Function**: The script will prompt you to input the minimum threshold values for various material properties. It will automatically filter out unqualified materials based on your criteria.
- **Output**: The qualified materials are saved to `filtered_materials.csv` (and `filtered_materials_oxa.csv`).

### Step 3: Material Analysis
Run `hou.py`.
- **Function**: This script analyzes the qualified materials (from `filtered_materials.csv`). It evaluates specific engineering aspects, including UV stability, suitable 3D printers, material testing methods, and failure models.
- **Output**: The final analysis results will be generated based on the qualified materials.

## File Structure
- `CSV create.py`: Web scraper for Polymaker data.
- `main.py`: Interactive filtering script based on property thresholds.
- `hou.py`: Advanced material analysis script.
- `polymaker_materials_full.csv`: Raw data (generated after Step 1).
- `filtered_materials.csv`: Filtered data (generated after Step 2).

##  Contact
Author: ZIWEN WNAG ID:2767612
Email: zxw412@student.bham.ac.uk
