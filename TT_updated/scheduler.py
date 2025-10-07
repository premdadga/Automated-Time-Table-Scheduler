"""
Scheduler module for timetable generation
Handles room allocation, scheduling logic, and constraints
"""
import pandas as pd
import random
from config import config
from utils import (is_basket_course, get_basket_group, is_break_time, 
                   is_slot_reserved, is_preferred_slot)

def find_adjacent_lab_room(room_id, rooms):
    """Find adjacent lab room based on room numbering"""
    if not room_id:
        return None
    
    current_num = int(''.join(filter(str.isdigit, rooms[room_id]['roomNumber'])))
    current_floor = current_num // 100
    
    for rid, room in rooms.items():
        if rid != room_id and room['type'] == rooms[room_id]['type']:
            room_num = int(''.join(filter(str.isdigit, room['roomNumber'])))
            if room_num // 100 == current_floor and abs(room_num - current_num) == 1:
                return rid
    return None

def try_room_allocation(rooms, course_type, required_capacity, day, 
                       start_slot, duration, used_room_ids):
    """Try allocating rooms of a certain type"""
    for room_id, room in rooms.items():
        if room_id in used_room_ids or room['type'].upper() == 'LIBRARY':
            continue
            
        # For lectures and tutorials
        if course_type in ['LEC', 'TUT', 'SS']:
            if not ('LECTURE_ROOM' in room['type'].upper() or 'SEATER' in room['type'].upper()):
                continue
        # For labs
        elif course_type == 'COMPUTER_LAB' and room['type'].upper() != 'COMPUTER_LAB':
            continue
        elif course_type == 'HARDWARE_LAB' and room['type'].upper() != 'HARDWARE_LAB':
            continue
            
        # Check capacity
        if course_type not in ['COMPUTER_LAB', 'HARDWARE_LAB'] and room['capacity'] < required_capacity:
            continue

        # Check availability
        slots_free = True
        for i in range(duration):
            if start_slot + i in room['schedule'][day]:
                slots_free = False
                break
                
        if slots_free:
            for i in range(duration):
                room['schedule'][day].add(start_slot + i)
            return room_id
                
    return None

def find_suitable_room(course_type, department, semester, day, start_slot, 
                      duration, rooms, batch_info, timetable, course_code="", 
                      used_rooms=None):
    """Find suitable room considering student numbers"""
    if not rooms:
        return "DEFAULT_ROOM"
    
    required_capacity = 60
    is_basket = is_basket_course(course_code)
    total_students = None
    
    try:
        df = pd.read_csv('combined.csv')
        
        if course_code and not is_basket:
            course_row = df[df['Course Code'] == course_code]
            if not course_row.empty and 'total_students' in course_row.columns:
                try:
                    val = course_row['total_students'].iloc[0]
                    if pd.notna(val) and str(val).isdigit():
                        total_students = int(val)
                except (ValueError, TypeError):
                    pass
        elif is_basket:
            course_row = df[df['Course Code'] == course_code]
            if not course_row.empty and 'total_students' in course_row.columns:
                try:
                    val = course_row['total_students'].iloc[0]
                    if pd.notna(val) and str(val).isdigit():
                        total_students = int(val)
                    else:
                        elective_info = batch_info.get(('ELECTIVE', course_code))
                        if elective_info:
                            total_students = elective_info['section_size']
                except (ValueError, TypeError):
                    elective_info = batch_info.get(('ELECTIVE', course_code))
                    if elective_info:
                        total_students = elective_info['section_size']
        else:
            dept_info = batch_info.get((department, semester))
            if dept_info:
                total_students = dept_info['section_size']
    except Exception as e:
        print(f"Warning: Error getting total_students: {e}")
    
    if total_students:
        required_capacity = total_students
    elif batch_info:
        if is_basket:
            elective_info = batch_info.get(('ELECTIVE', course_code))
            if elective_info:
                required_capacity = elective_info['section_size']
        else:
            dept_info = batch_info.get((department, semester))
            if dept_info:
                required_capacity = dept_info['section_size']

    used_room_ids = set() if used_rooms is None else used_rooms

    # Large class handling
    if course_type in ['LEC', 'TUT', 'SS'] and required_capacity > 70:
        seater_120_rooms = {rid: room for rid, room in rooms.items() 
                           if 'SEATER_120' in room['type'].upper()}
        
        if required_capacity > 120:
            seater_240_rooms = {rid: room for rid, room in rooms.items() 
                              if 'SEATER_240' in room['type'].upper()}
            
            room_id = try_room_allocation(seater_240_rooms, 'LEC', required_capacity,
                                        day, start_slot, duration, used_room_ids)
            if room_id:
                return room_id
                
        room_id = try_room_allocation(seater_120_rooms, 'LEC', required_capacity,
                                    day, start_slot, duration, used_room_ids)
        if room_id:
            return room_id

    # Lab handling with adjacent rooms
    if course_type in ['COMPUTER_LAB', 'HARDWARE_LAB']:
        dept_info = batch_info.get((department, semester))
        if dept_info and dept_info['total'] > config.STANDARD_LAB_CAPACITY:
            for room_id, room in rooms.items():
                if room_id in used_room_ids or room['type'].upper() != course_type:
                    continue
                    
                slots_free = True
                for i in range(duration):
                    if start_slot + i in room['schedule'][day]:
                        slots_free = False
                        break
                
                if slots_free:
                    adjacent_room = find_adjacent_lab_room(room_id, rooms)
                    if adjacent_room and adjacent_room not in used_room_ids:
                        adjacent_free = True
                        for i in range(duration):
                            if start_slot + i in rooms[adjacent_room]['schedule'][day]:
                                adjacent_free = False
                                break
                        
                        if adjacent_free:
                            for i in range(duration):
                                room['schedule'][day].add(start_slot + i)
                                rooms[adjacent_room]['schedule'][day].add(start_slot + i)
                            return f"{room_id},{adjacent_room}"
                            
        return try_room_allocation(rooms, course_type, required_capacity, 
                                  day, start_slot, duration, used_room_ids)

    # Lecture/tutorial handling
    if course_type in ['LEC', 'TUT', 'SS'] or is_basket:
        lecture_rooms = {rid: room for rid, room in rooms.items() 
                        if 'LECTURE_ROOM' in room['type'].upper()}
        
        seater_rooms = {rid: room for rid, room in rooms.items()
                       if 'SEATER' in room['type'].upper()}
        
        # Basket course special handling
        if is_basket:
            basket_group = get_basket_group(course_code)
            basket_used_rooms = set()
            basket_group_rooms = {}
            
            room_usage = {rid: sum(len(room['schedule'][d]) for d in range(len(config.DAYS))) 
                         for rid, room in rooms.items()}
            
            sorted_lecture_rooms = dict(sorted(lecture_rooms.items(), 
                                             key=lambda x: room_usage[x[0]]))
            sorted_seater_rooms = dict(sorted(seater_rooms.items(),
                                            key=lambda x: room_usage[x[0]]))
            
            for room_dict in [sorted_lecture_rooms, sorted_seater_rooms]:
                for room_id, room in room_dict.items():
                    is_used = False
                    for slot in range(start_slot, start_slot + duration):
                        if slot in rooms[room_id]['schedule'][day]:
                            if slot in timetable[day]:
                                slot_data = timetable[day][slot]
                                if (slot_data['classroom'] == room_id and 
                                    slot_data['type'] is not None):
                                    slot_code = slot_data.get('code', '')
                                    if get_basket_group(slot_code) == basket_group:
                                        basket_group_rooms[slot_code] = room_id
                                    else:
                                        basket_used_rooms.add(room_id)
                            is_used = True
                            break
                    
                    if not is_used and room_id not in basket_used_rooms:
                        if 'capacity' in room and room['capacity'] >= required_capacity:
                            for i in range(duration):
                                room['schedule'][day].add(start_slot + i)
                            return room_id
            
            if course_code in basket_group_rooms:
                return basket_group_rooms[course_code]
            
            room_id = try_room_allocation(lecture_rooms, 'LEC', required_capacity,
                                        day, start_slot, duration, basket_used_rooms)
            
            if not room_id:
                room_id = try_room_allocation(seater_rooms, 'LEC', required_capacity,
                                            day, start_slot, duration, basket_used_rooms)
            
            if room_id:
                basket_group_rooms[course_code] = room_id
            
            return room_id

        # Non-basket courses
        room_id = try_room_allocation(lecture_rooms, 'LEC', required_capacity,
                                    day, start_slot, duration, used_room_ids)
        if not room_id:
            room_id = try_room_allocation(seater_rooms, 'LEC', required_capacity,
                                        day, start_slot, duration, used_room_ids)
        return room_id
    
    return try_room_allocation(rooms, course_type, required_capacity,
                             day, start_slot, duration, used_room_ids)

def get_basket_group_slots(timetable, day, basket_group):
    """Find existing slots with courses from same basket group"""
    basket_slots = []
    for slot_idx, slot in timetable[day].items():
        code = slot.get('code', '')
        if code and get_basket_group(code) == basket_group:
            basket_slots.append(slot_idx)
    return basket_slots

def is_lecture_scheduled(timetable, day, start_slot, end_slot):
    """Check if lecture scheduled in time range"""
    for slot in range(start_slot, end_slot):
        if (slot < len(timetable[day]) and 
            timetable[day][slot]['type'] and 
            timetable[day][slot]['type'] in ['LEC', 'LAB', 'TUT']):
            return True
    return False

def check_faculty_daily_components(professor_schedule, faculty, day, department, 
                                   semester, section, timetable, course_code=None, 
                                   activity_type=None):
    """Check faculty/course scheduling constraints"""
    component_count = 0
    faculty_courses = set()
    
    for slot in timetable[day].values():
        if slot['faculty'] == faculty and slot['type'] in ['LEC', 'LAB', 'TUT']:
            slot_code = slot.get('code', '')
            if slot_code:
                if not is_basket_course(slot_code):
                    component_count += 1
                elif slot_code not in faculty_courses:
                    component_count += 1
                    faculty_courses.add(slot_code)
    
    # Special handling for basket courses
    if course_code and is_basket_course(course_code):
        basket_group = get_basket_group(course_code)
        existing_slots = get_basket_group_slots(timetable, day, basket_group)
        if existing_slots:
            return component_count < 3
    
    return component_count < config.MAX_DAILY_COMPONENTS

def check_faculty_course_gap(professor_schedule, timetable, faculty, course_code, 
                            day, start_slot, time_slots):
    """Check if there is sufficient gap between sessions"""
    slots_per_hour = 2
    required_gap = config.MIN_COURSE_GAP_HOURS * slots_per_hour
    
    # Check previous slots
    for i in range(max(0, start_slot - required_gap), start_slot):
        if i in professor_schedule[faculty][day]:
            slot_data = timetable[day][i]
            if slot_data['code'] == course_code and slot_data['type'] in ['LEC', 'TUT']:
                return False
                
    # Check next slots  
    for i in range(start_slot + 1, min(len(time_slots), start_slot + required_gap)):
        if i in professor_schedule[faculty][day]:
            slot_data = timetable[day][i]
            if slot_data['code'] == course_code and slot_data['type'] in ['LEC', 'TUT']:
                return False
    
    return True

def get_best_slots(timetable, professor_schedule, faculty, day, duration, 
                  reserved_slots, semester, department, faculty_preferences, 
                  time_slots, lunch_breaks):
    """Find best available consecutive slots"""
    best_slots = []
    preferred_slots = []
    
    for start_slot in range(len(time_slots) - duration + 1):
        slots_free = True
        
        for i in range(duration):
            current_slot = start_slot + i
            
            if duration == config.LAB_DURATION:
                # For labs, block all slots
                if (current_slot in professor_schedule[faculty][day] or
                    timetable[day][current_slot]['type'] is not None or
                    is_break_time(time_slots[current_slot], semester, lunch_breaks) or
                    is_slot_reserved(time_slots[current_slot], config.DAYS[day], 
                                   semester, department, reserved_slots)):
                    slots_free = False
                    break
            else:
                # For lectures/tutorials
                if (current_slot in professor_schedule[faculty][day] or
                    (timetable[day][current_slot]['type'] is not None and
                     not is_basket_course(timetable[day][current_slot].get('code', ''))) or
                    is_break_time(time_slots[current_slot], semester, lunch_breaks) or 
                    is_slot_reserved(time_slots[current_slot], config.DAYS[day], 
                                   semester, department, reserved_slots)):
                    slots_free = False
                    break

        if slots_free:
            if duration == config.LAB_DURATION:
                slot_time = time_slots[start_slot][0]
                if slot_time < config.LUNCH_WINDOW_START:
                    preferred_slots.append(start_slot)
                else:
                    best_slots.append(start_slot)
            else:
                if is_preferred_slot(faculty, day, time_slots[start_slot], 
                                   faculty_preferences):
                    preferred_slots.append(start_slot)
                else:
                    best_slots.append(start_slot)
    
    return preferred_slots + best_slots

def unscheduled_reason(course, department, semester, professor_schedule, 
                      rooms, component_type, check_attempts):
    """Generate reason for unscheduled component"""
    faculty = course['Faculty']
    code = str(course['Course Code'])
    
    # Check faculty availability
    faculty_slots_used = 0
    for day in range(len(config.DAYS)):
        if faculty in professor_schedule and day in professor_schedule[faculty]:
            faculty_slots_used += len(professor_schedule[faculty][day])
    
    if faculty_slots_used > 20:
        return f"Faculty '{faculty}' already has {faculty_slots_used/2:.1f} hours scheduled"
    
    # Check room availability
    if component_type == 'LAB':
        lab_rooms_available = False
        for _, room in rooms.items():
            if 'LAB' in room['type'].upper() or 'COMPUTER' in room['type'].upper():
                lab_rooms_available = True
                break
        
        if not lab_rooms_available:
            return "No suitable lab rooms available"
        
        lab_rooms_free_slots = 0
        for rid, room in rooms.items():
            if 'LAB' in room['type'].upper() or 'COMPUTER' in room['type'].upper():
                total_slots = len(config.DAYS) * (len(generate_time_slots()) - config.LAB_DURATION)
                used_slots = sum(len(room['schedule'].get(day, [])) 
                               for day in range(len(config.DAYS)))
                lab_rooms_free_slots += (total_slots - used_slots)
        
        if lab_rooms_free_slots < 5:
            return f"Lab rooms almost fully booked ({lab_rooms_free_slots} slots left)"
    
    # Check for large classes
    if 'total_students' in course and pd.notna(course['total_students']):
        try:
            total_students = int(course['total_students'])
            if total_students > 100:
                large_rooms_available = False
                for _, room in rooms.items():
                    if room['type'].upper() in ['SEATER_120', 'SEATER_240']:
                        large_rooms_available = True
                        break
                
                if not large_rooms_available:
                    return f"No rooms for {total_students} students"
        except (ValueError, TypeError):
            pass
    
    if check_attempts > 800:
        return f"No suitable timeslot after {check_attempts} attempts"
    
    duration_map = {
        'LEC': f"{config.LECTURE_DURATION/2} hour",
        'LAB': f"{config.LAB_DURATION/2} hour",
        'TUT': f"{config.TUTORIAL_DURATION/2} hour"
    }
    duration_str = duration_map.get(component_type, "")
    
    return f"Could not find {duration_str} timeslot for {code} {component_type}"

def generate_time_slots():
    """Helper to generate time slots (imported from utils in actual use)"""
    from utils import generate_time_slots as gen_slots
    return gen_slots()