#!/bin/bash
# Pipeline stage job (forcing_Daymet): the 1 km cell-mean elevation of each Daymet cell, for MetSim.
#SBATCH --job-name=ngidf-delev
#SBATCH --partition=t2small
#SBATCH --qos=tier2
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
#SBATCH --time=01:00:00
REPO=$(sed -n 's/^REPO=//p' "$1" | tr -d "'"); source "$REPO/config/env.sh" "$1"
ngidf_activate "$GEO_ENV"
python -I "$REPO/scripts/daymet/cell_elevation.py" "$PLACES_CSV" "$AUTHOR_ELEVATION" "$DEM_DIR" "$PIXEL_DIR" \
    "$OUT/elevation.csv"
