"""
Main module for timetable generation
Orchestrates the entire timetable generation process
"""
import pandas as pd
import random
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Border, Side, Alignment, Font
from openpyxl.utils import get_column_letter

from config import config
from utils import (
    UnscheduledComponent, generate_time_slots, calculate_lunch_breaks,
    load_rooms, load_batch_data, load_reserved_slots, load_faculty_preferences,
    load_course_data, is_basket_course, get_basket_group, select_faculty,
    calculate_required_slots, get_course_priority, get_required_room_type,
    is_break_time, is_slot_reserved
)
from scheduler import (
    find_suitable_room, check_faculty_daily_components, check_faculty_course_gap,
    get_best_slots, is_lecture_scheduled, get_basket_group_slots
)


def generate_all_timetables():
    """Main function to generate timetables for all departments"""
    
    # Initialize data structures
    TIME_SLOTS = generate_time_slots()
    reserved_slots = load_reserved_slots()
    faculty_preferences = load_faculty_preferences()
    rooms = load_rooms()
    batch_info = load_batch_data()
    df = load_course_data()
    
    workbooks = {}
    professor_schedule = {}
    unscheduled_components = set()
    self_study_courses = []
    
    # Calculate lunch breaks
    all_semesters = sorted(set(int(str(sem)[0]) for sem in df['Semester'].unique()))
    lunch_breaks = calculate_lunch_breaks(all_semesters)
    
    # Process each department
    for department in df['Department'].unique():
        wb = Workbook()
        wb.remove(wb.active)
        workbooks[department] = wb
        
        course_faculty_assignments = {}
        
        # Process each semester
        for semester in df[df['Department'] == department]['Semester'].unique():
            courses = df[(df['Department'] == department) & 
                        (df['Semester'] == semester) &
                        ((df['Schedule'].fillna('Yes').str.upper() == 'YES') | 
                         (df['Schedule'].isna()))].copy()
            
            if courses.empty:
                continue

            # Identify self-study only courses
            for _, course in courses.iterrows():
                l = int(course['L']) if pd.notna(course['L']) else 0
                t = int(course['T']) if pd.notna(course['T']) else 0
                p = int(course['P']) if pd.notna(course['P']) else 0
                s = int(course['S']) if pd.notna(course['S']) else 0
                
                if s > 0 and l == 0 and t == 0 and p == 0:
                    self_study_courses.append({
                        'code': str(course['Course Code']),
                        'name': str(course['Course Name']),
                        'faculty': str(course['Faculty']),
                        'department': department,
                        'semester': semester
                    })

            # Sort courses by priority
            courses['priority'] = courses.apply(get_course_priority, axis=1)
            courses = courses.sort_values('priority', ascending=False)

            # Get section info
            dept_info = batch_info.get((department, semester))
            num_sections = dept_info['num_sections'] if dept_info else 1

            # Generate timetable for each section
            for section in range(num_sections):
                section_title = (f"{department}_{semester}" if num_sections == 1 
                               else f"{department}_{semester}_{chr(65+section)}")
                ws = wb.create_sheet(title=section_title)
                
                # Initialize timetable
                timetable = {
                    day: {
                        slot: {
                            'type': None, 'code': '', 'name': '', 
                            'faculty': '', 'classroom': ''
                        } 
                        for slot in range(len(TIME_SLOTS))
                    } 
                    for day in range(len(config.DAYS))
                }
                
                # Create color mappings
                subject_color_map = {}
                course_faculty_map = {}
                color_idx = 0
                
                for _, course in courses.iterrows():
                    code = str(course['Course Code'])
                    if code not in subject_color_map and code and code != 'nan':
                        if is_basket_course(code):
                            basket_group = get_basket_group(code)
                            subject_color_map[code] = config.BASKET_GROUP_COLORS.get(
                                basket_group, 
                                config.SUBJECT_COLORS[color_idx % len(config.SUBJECT_COLORS)]
                            )
                        else:
                            subject_color_map[code] = config.SUBJECT_COLORS[
                                color_idx % len(config.SUBJECT_COLORS)
                            ]
                        course_faculty_map[code] = {
                            'name': str(course['Course Name']),
                            'faculty': str(course['Faculty'])
                        }
                        color_idx += 1

                # Schedule courses
                schedule_courses(courses, timetable, professor_schedule, rooms, 
                               batch_info, reserved_slots, faculty_preferences,
                               TIME_SLOTS, lunch_breaks, department, semester, 
                               section, num_sections, course_faculty_assignments,
                               unscheduled_components)

                # Write timetable to Excel
                write_timetable_to_excel(ws, timetable, TIME_SLOTS, semester, 
                                        lunch_breaks, subject_color_map, 
                                        course_faculty_map, self_study_courses,
                                        unscheduled_components, department, 
                                        num_sections, section)

    # Save workbooks
    output_files = []
    for department, wb in workbooks.items():
        filename = f"timetable_{department}.xlsx"
        wb.save(filename)
        print(f"Timetable for {department} saved as {filename}")
        output_files.append(filename)
    
    return output_files


def schedule_courses(courses, timetable, professor_schedule, rooms, batch_info,
                    reserved_slots, faculty_preferences, TIME_SLOTS, lunch_breaks,
                    department, semester, section, num_sections, 
                    course_faculty_assignments, unscheduled_components):
    """Schedule all courses for a section"""
    
    for _, course in courses.iterrows():
        code = str(course['Course Code'])
        name = str(course['Course Name'])
        faculty_str = str(course['Faculty'])
        
        # Faculty selection logic
        if not any(code.startswith(f'B{i}') for i in range(1, 10)):
            if code in course_faculty_assignments:
                if '/' in faculty_str:
                    faculty_options = [f.strip() for f in faculty_str.split('/')] 
                    available_faculty = [f for f in faculty_options 
                                       if f not in course_faculty_assignments[code]]
                    faculty = available_faculty[0] if available_faculty else select_faculty(faculty_str)
                else:
                    faculty = select_faculty(faculty_str)
            else:
                faculty = select_faculty(faculty_str)
                course_faculty_assignments[code] = [faculty]
        else:
            faculty = select_faculty(faculty_str)
        
        lecture_sessions, tutorial_sessions, lab_sessions, self_study_sessions = \
            calculate_required_slots(course)
        
        if faculty not in professor_schedule:
            professor_schedule[faculty] = {day: set() for day in range(len(config.DAYS))}

        # Schedule lectures
        schedule_activity(course, 'LEC', lecture_sessions, faculty, code, name,
                         timetable, professor_schedule, rooms, batch_info,
                         reserved_slots, faculty_preferences, TIME_SLOTS,
                         lunch_breaks, department, semester, section,
                         unscheduled_components, config.LECTURE_DURATION)

        # Schedule tutorials
        schedule_activity(course, 'TUT', tutorial_sessions, faculty, code, name,
                         timetable, professor_schedule, rooms, batch_info,
                         reserved_slots, faculty_preferences, TIME_SLOTS,
                         lunch_breaks, department, semester, section,
                         unscheduled_components, config.TUTORIAL_DURATION)

        # Schedule labs
        if lab_sessions > 0:
            room_type = get_required_room_type(course)
            schedule_labs(course, lab_sessions, faculty, code, name, room_type,
                         timetable, professor_schedule, rooms, batch_info,
                         reserved_slots, faculty_preferences, TIME_SLOTS,
                         lunch_breaks, department, semester, section,
                         unscheduled_components)

        # Schedule self-study
        schedule_activity(course, 'SS', self_study_sessions, faculty, code, name,
                         timetable, professor_schedule, rooms, batch_info,
                         reserved_slots, faculty_preferences, TIME_SLOTS,
                         lunch_breaks, department, semester, section,
                         unscheduled_components, config.SELF_STUDY_DURATION)


def schedule_activity(course, activity_type, sessions, faculty, code, name,
                     timetable, professor_schedule, rooms, batch_info,
                     reserved_slots, faculty_preferences, TIME_SLOTS,
                     lunch_breaks, department, semester, section,
                     unscheduled_components, duration):
    """Schedule a specific activity type (LEC/TUT/SS)"""
    
    for _ in range(sessions):
        scheduled = False
        attempts = 0
        
        while not scheduled and attempts < config.MAX_SCHEDULING_ATTEMPTS:
            day = random.randint(0, len(config.DAYS)-1)
            start_slot = random.randint(0, len(TIME_SLOTS)-duration)
            
            # Check faculty-course gap
            if not check_faculty_course_gap(professor_schedule, timetable, faculty, 
                                           code, day, start_slot, TIME_SLOTS):
                attempts += 1
                continue
            
            # Check reserved slots
            slots_reserved = any(is_slot_reserved(TIME_SLOTS[start_slot + i], 
                                                config.DAYS[day], semester,
                                                department, reserved_slots) 
                               for i in range(duration))
            
            if slots_reserved:
                attempts += 1
                continue
            
            # Check faculty daily limit
            if not check_faculty_daily_components(professor_schedule, faculty, day, 
                                                 department, semester, section, 
                                                 timetable, code, activity_type):
                attempts += 1
                continue
            
            # Check slot availability
            slots_free = True
            for i in range(duration):
                current_slot = start_slot + i
                if (current_slot in professor_schedule[faculty][day] or 
                    timetable[day][current_slot]['type'] is not None or
                    is_break_time(TIME_SLOTS[current_slot], semester, lunch_breaks)):
                    slots_free = False
                    break
                
                # Check for breaks between lectures
                if activity_type == 'LEC':
                    if current_slot > 0:
                        if is_lecture_scheduled(timetable, day, 
                                               max(0, current_slot - config.BREAK_DURATION), 
                                               current_slot):
                            slots_free = False
                            break
                    
                    if current_slot < len(TIME_SLOTS) - 1:
                        if is_lecture_scheduled(timetable, day, current_slot + 1,
                                               min(len(TIME_SLOTS), 
                                                   current_slot + config.BREAK_DURATION + 1)):
                            slots_free = False
                            break
            
            if slots_free:
                room_type = 'LECTURE_ROOM' if activity_type != 'LAB' else get_required_room_type(course)
                room_id = find_suitable_room(room_type, department, semester, 
                                            day, start_slot, duration, 
                                            rooms, batch_info, timetable, code)
                
                if room_id:
                    # Mark slots as used
                    for i in range(duration):
                        professor_schedule[faculty][day].add(start_slot+i)
                        timetable[day][start_slot+i]['type'] = activity_type
                        timetable[day][start_slot+i]['code'] = code if i == 0 else ''
                        timetable[day][start_slot+i]['name'] = name if i == 0 else ''
                        timetable[day][start_slot+i]['faculty'] = faculty if i == 0 else ''
                        timetable[day][start_slot+i]['classroom'] = room_id if i == 0 else ''
                    scheduled = True
            attempts += 1
        
        if not scheduled:
            unscheduled_components.add(
                UnscheduledComponent(department, semester, code, name, 
                                   faculty, activity_type, 1, section)
            )


def schedule_labs(course, lab_sessions, faculty, code, name, room_type,
                 timetable, professor_schedule, rooms, batch_info,
                 reserved_slots, faculty_preferences, TIME_SLOTS,
                 lunch_breaks, department, semester, section,
                 unscheduled_components):
    """Schedule lab sessions"""
    
    for _ in range(lab_sessions):
        scheduled = False
        days = list(range(len(config.DAYS)))
        random.shuffle(days)
        
        for day in days:
            possible_slots = get_best_slots(timetable, professor_schedule, 
                                          faculty, day, config.LAB_DURATION, 
                                          reserved_slots, semester, department, 
                                          faculty_preferences, TIME_SLOTS, lunch_breaks)
            
            for start_slot in possible_slots:
                room_id = find_suitable_room(room_type, department, semester,
                                           day, start_slot, config.LAB_DURATION,
                                           rooms, batch_info, timetable, code)
                
                if room_id:
                    classroom = (room_id if ',' not in str(room_id) 
                               else f"{room_id.split(',')[0]}+{room_id.split(',')[1]}")
                    
                    for i in range(config.LAB_DURATION):
                        professor_schedule[faculty][day].add(start_slot+i)
                        timetable[day][start_slot+i]['type'] = 'LAB'
                        timetable[day][start_slot+i]['code'] = code if i == 0 else ''
                        timetable[day][start_slot+i]['name'] = name if i == 0 else ''
                        timetable[day][start_slot+i]['faculty'] = faculty if i == 0 else ''
                        timetable[day][start_slot+i]['classroom'] = classroom if i == 0 else ''
                    scheduled = True
                    break
            
            if scheduled:
                break
        
        if not scheduled:
            unscheduled_components.add(
                UnscheduledComponent(department, semester, code, name,
                                   faculty, 'LAB', 1, section,
                                   "Could not find suitable room and time slot")
            )


def write_timetable_to_excel(ws, timetable, TIME_SLOTS, semester, lunch_breaks,
                            subject_color_map, course_faculty_map, 
                            self_study_courses, unscheduled_components,
                            department, num_sections, section):
    """Write timetable data to Excel worksheet"""
    
    # Write header
    header = ['Day'] + [f"{slot[0].strftime('%H:%M')}-{slot[1].strftime('%H:%M')}" 
                       for slot in TIME_SLOTS]
    ws.append(header)
    
    # Style header
    header_fill = PatternFill(start_color=config.ACTIVITY_COLORS['HEADER'], 
                             end_color=config.ACTIVITY_COLORS['HEADER'], 
                             fill_type="solid")
    header_font = Font(bold=True)
    header_alignment = Alignment(horizontal='center', vertical='center')
    
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_alignment
    
    # Define fills and borders
    border = Border(left=Side(style='thin'), right=Side(style='thin'),
                   top=Side(style='thin'), bottom=Side(style='thin'))
    break_fill = PatternFill(start_color=config.ACTIVITY_COLORS['BREAK'], 
                            end_color=config.ACTIVITY_COLORS['BREAK'], 
                            fill_type="solid")
    
    # Write timetable rows
    for day_idx, day in enumerate(config.DAYS):
        row_num = day_idx + 2
        ws.append([day])
        
        merge_ranges = []
        
        for slot_idx in range(len(TIME_SLOTS)):
            cell_value = ''
            cell_fill = None
            
            if is_break_time(TIME_SLOTS[slot_idx], semester, lunch_breaks):
                cell_value = "BREAK"
                cell_fill = break_fill
            elif timetable[day_idx][slot_idx]['type']:
                activity_type = timetable[day_idx][slot_idx]['type']
                code = timetable[day_idx][slot_idx]['code']
                classroom = timetable[day_idx][slot_idx]['classroom']
                faculty = timetable[day_idx][slot_idx]['faculty']
                
                if code:
                    duration = {
                        'LEC': config.LECTURE_DURATION,
                        'LAB': config.LAB_DURATION,
                        'TUT': config.TUTORIAL_DURATION,
                        'SS': config.SELF_STUDY_DURATION
                    }.get(activity_type, 1)
                    
                    if code in subject_color_map:
                        cell_fill = PatternFill(start_color=subject_color_map[code],
                                              end_color=subject_color_map[code],
                                              fill_type="solid")
                    
                    if code and is_basket_course(code):
                        cell_value = format_basket_course_cell(code, timetable, 
                                                              day_idx, activity_type)
                    else:
                        cell_value = f"{code} {activity_type}\n{classroom}\n{faculty}"
                    
                    if duration > 1:
                        start_col = get_column_letter(slot_idx + 2)
                        end_col = get_column_letter(slot_idx + duration + 1)
                        merge_range = f"{start_col}{row_num}:{end_col}{row_num}"
                        merge_ranges.append((merge_range, cell_fill))
            
            cell = ws.cell(row=row_num, column=slot_idx+2, value=cell_value)
            if cell_fill:
                cell.fill = cell_fill
            cell.border = border
            cell.alignment = Alignment(wrap_text=True, vertical='center', 
                                      horizontal='center')
        
        # Apply merges
        for merge_range, fill in merge_ranges:
            ws.merge_cells(merge_range)
            merged_cell = ws[merge_range.split(':')[0]]
            merged_cell.fill = fill
            merged_cell.alignment = Alignment(wrap_text=True, vertical='center', 
                                            horizontal='center')

    # Set column widths
    for col_idx in range(1, len(TIME_SLOTS)+2):
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = 15
    
    for row in ws.iter_rows(min_row=2, max_row=len(config.DAYS)+1):
        ws.row_dimensions[row[0].row].height = 40

    # Add additional sections
    current_row = len(config.DAYS) + 4
    current_row = write_self_study_section(ws, current_row, self_study_courses, 
                                          department, semester)
    current_row = write_unscheduled_section(ws, current_row, unscheduled_components, 
                                           department, semester, section, 
                                           num_sections, border)
    write_legend(ws, current_row, subject_color_map, course_faculty_map, border)


def format_basket_course_cell(code, timetable, day_idx, activity_type):
    """Format cell content for basket courses"""
    basket_group = get_basket_group(code)
    basket_codes = set()
    basket_details = {}
    
    for slot_id, slot_data in timetable[day_idx].items():
        slot_code = slot_data.get('code', '')
        if (slot_data.get('type') == activity_type and 
            get_basket_group(slot_code) == basket_group):
            basket_codes.add(slot_code)
            if slot_code not in basket_details:
                basket_details[slot_code] = {
                    'faculty': slot_data['faculty'],
                    'room': slot_data['classroom']
                }
    
    if basket_codes:
        basket_header = f"{basket_group} Courses\n"
        codes_str = ', '.join(sorted(basket_codes))
        course_details = [
            f"{code}: {details['faculty']} ({details['room']})"
            for code, details in sorted(basket_details.items())
            if code and details['faculty'] and details['room']
        ]
        
        return f"{basket_header}{codes_str}\n" + "\n".join(course_details)
    return ""


def write_self_study_section(ws, current_row, self_study_courses, department, semester):
    """Write self-study only courses section"""
    if self_study_courses:
        ws.cell(row=current_row, column=1, value="Self-Study Only Courses")
        ws.cell(row=current_row, column=1).font = Font(bold=True)
        current_row += 1
        
        headers = ['Course Code', 'Course Name', 'Faculty']
        for col, header in enumerate(headers, 1):
            ws.cell(row=current_row, column=col, value=header)
            ws.cell(row=current_row, column=col).font = Font(bold=True)
        current_row += 1
        
        for course in self_study_courses:
            if course['department'] == department and course['semester'] == semester:
                ws.cell(row=current_row, column=1, value=course['code'])
                ws.cell(row=current_row, column=2, value=course['name'])
                ws.cell(row=current_row, column=3, value=course['faculty'])
                current_row += 1
        
        current_row += 2
    
    return current_row


def write_unscheduled_section(ws, current_row, unscheduled_components, 
                              department, semester, section, num_sections, border):
    """Write unscheduled components section"""
    dept_unscheduled = [c for c in unscheduled_components 
                        if c.department == department and 
                        c.semester == semester and
                        (c.section == section if num_sections > 1 else True)]

    if dept_unscheduled:
        current_row += 2
        unsch_title = ws.cell(row=current_row, column=1, value="Unscheduled Components")
        unsch_title.font = Font(bold=True, size=12, color="FF0000")
        current_row += 2

        headers = ['Course Code', 'Course Name', 'Faculty', 'Component', 'Sessions', 'Reason']
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=current_row, column=col, value=header)
            cell.font = Font(bold=True)
            cell.border = border
            cell.fill = PatternFill(start_color=config.ACTIVITY_COLORS['UNSCHEDULED'], 
                                   end_color=config.ACTIVITY_COLORS['UNSCHEDULED'], 
                                   fill_type="solid")
            cell.alignment = Alignment(horizontal='center', vertical='center')
            ws.column_dimensions[get_column_letter(col)].width = 20
        current_row += 1

        for comp in dept_unscheduled:
            cells = [
                (comp.code, None),
                (comp.name, None),
                (comp.faculty, None),
                (comp.component_type, None),
                (comp.sessions, None),
                (comp.reason or "Could not find suitable slot", None)
            ]
            
            for col, (value, fill) in enumerate(cells, 1):
                cell = ws.cell(row=current_row, column=col, value=value)
                cell.border = border
                cell.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
            current_row += 1
        
        current_row += 2
    
    return current_row


def write_legend(ws, current_row, subject_color_map, course_faculty_map, border):
    """Write legend section"""
    legend_title = ws.cell(row=current_row, column=1, value="Legend")
    legend_title.font = Font(bold=True, size=12)
    current_row += 2

    # Set column widths
    ws.column_dimensions['A'].width = 20
    ws.column_dimensions['B'].width = 40
    ws.column_dimensions['C'].width = 30
    ws.column_dimensions['D'].width = 15

    # Add headers
    legend_headers = ['Subject Code', 'Subject Name', 'Faculty', 'Color']
    for col, header in enumerate(legend_headers, 1):
        cell = ws.cell(row=current_row, column=col, value=header)
        cell.font = Font(bold=True)
        cell.border = border
        cell.fill = PatternFill(start_color=config.ACTIVITY_COLORS['LEGEND'], 
                               end_color=config.ACTIVITY_COLORS['LEGEND'], 
                               fill_type="solid")
        cell.alignment = Alignment(horizontal='center', vertical='center')
    current_row += 1

    # Add subject entries
    for code, color in subject_color_map.items():
        if code in course_faculty_map:
            ws.row_dimensions[current_row].height = 25
            
            cells = [
                (code, None),
                (course_faculty_map[code]['name'], None),
                (course_faculty_map[code]['faculty'], None),
                ('', PatternFill(start_color=color, end_color=color, fill_type="solid"))
            ]
            
            for col, (value, fill) in enumerate(cells, 1):
                cell = ws.cell(row=current_row, column=col, value=value)
                cell.border = border
                if fill:
                    cell.fill = fill
                cell.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
            
            current_row += 1


if __name__ == "__main__":
    generate_all_timetables()