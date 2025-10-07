"""
Configuration module for timetable generation
Handles loading and storing all configuration parameters
"""
import json
from datetime import time

class Config:
    """Configuration class for timetable generation"""
    
    def __init__(self):
        # Load duration constants from config file
        durations = self.load_config()
        
        # Duration constants (in 30-min slots)
        self.HOUR_SLOTS = durations['hour_slots']
        self.LECTURE_DURATION = durations['lecture_duration']
        self.LAB_DURATION = durations['lab_duration']
        self.TUTORIAL_DURATION = durations['tutorial_duration']
        self.SELF_STUDY_DURATION = durations['self_study_duration']
        self.BREAK_DURATION = durations['break_duration']
        
        # Schedule constants
        self.DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
        self.START_TIME = time(9, 0)
        self.END_TIME = time(18, 30)
        
        # Lunch break parameters
        self.LUNCH_WINDOW_START = time(12, 30)
        self.LUNCH_WINDOW_END = time(14, 0)
        self.LUNCH_DURATION = 60  # minutes
        
        # Scheduling constraints
        self.MAX_DAILY_COMPONENTS = 2
        self.MIN_COURSE_GAP_HOURS = 3
        self.MAX_SCHEDULING_ATTEMPTS = 1000
        self.STANDARD_LAB_CAPACITY = 35
        self.DEFAULT_BATCH_SIZE = 70
        
        # Color palettes
        self.SUBJECT_COLORS = [
            "FFB6C1", "98FB98", "87CEFA", "DDA0DD", "F0E68C", 
            "E6E6FA", "FFDAB9", "B0E0E6", "FFA07A", "D8BFD8",
            "AFEEEE", "F08080", "90EE90", "ADD8E6", "FFB6C1"
        ]
        
        self.BASKET_GROUP_COLORS = {
            'B1': "FF9999", 'B2': "99FF99", 'B3': "9999FF",
            'B4': "FFFF99", 'B5': "FF99FF", 'B6': "99FFFF",
            'B7': "FFB366", 'B8': "B366FF", 'B9': "66FFB3"
        }
        
        # Activity type colors for Excel
        self.ACTIVITY_COLORS = {
            'LEC': "E6E6FA",
            'LAB': "98FB98",
            'TUT': "FFE4E1",
            'SS': "ADD8E6",
            'BREAK': "D3D3D3",
            'HEADER': "FFD700",
            'UNSCHEDULED': "FFE0E0",
            'LEGEND': "F0F0F0"
        }
    
    def load_config(self):
        """Load duration constants from config file"""
        try:
            with open('config.json', 'r') as f:
                config = json.load(f)
                return config['duration_constants']
        except:
            # Return defaults if config file not found
            return {
                'hour_slots': 2,
                'lecture_duration': 3,
                'lab_duration': 4,
                'tutorial_duration': 2,
                'self_study_duration': 2, 
                'break_duration': 1
            }

# Global config instance
config = Config()