# Boat Racing Tool

## What this project is
A Python desktop application for:
1. Plotting GPS coordinates and visualising boat racing tracks. I will define multiple different track configurations, Race, Long, Short, Start etc and define GPC co-ordinates of the fixed points that define the bouys of the track in degrees decimal minutes
2. Simulating and comparing lap times
3. Scraping race/timing data from web-based tools

## Tech stack
- Language: Python 3.x
- UI Framework: PyQt6
- GPS/mapping: [e.g. folium, matplotlib, geopandas — TBD]
- Web scraping: [e.g. BeautifulSoup, Selenium, Playwright — TBD]

## Project structure
- /scripts — original prototype scripts (reference only)
- /src — main application source code
- /src/ui — all PyQt6 UI components
- /src/core — business logic (GPS, simulation, scraping)
- /data — input/output data files

## Current status
Existing prototype scripts in /scripts folder. 
Now building these into a structured desktop app.

## Coding conventions
- Use type hints on all functions
- Each major feature in its own module
- Keep UI code separate from logic