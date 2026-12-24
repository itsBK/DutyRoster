"""Duty Roster Planning Application."""
import json
import os
from collections import Counter
from datetime import date, timedelta
from functools import wraps
from typing import List
from dotenv import load_dotenv

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.middleware.proxy_fix import ProxyFix
import calendar
from auth import hash_password, verify_password, generate_session_token
from database import Database, DayType
from scheduler import Scheduler


#TODO return valid response codes to every success/fail situation
#TODO guard all api against melicious entries/api calls

# Load configuration
def load_config(config_file: str) -> dict:
    """Load configuration from JSON file."""
    try:
        with open(config_file, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


# Initialize app
config = load_config('config.json')
load_dotenv()   # load .env file

SUPPORTED_LANGUAGES: List[str] = config["supported_languages"]
DEFAULT_LANGUAGE = config["default_language"]
MASTER_USER = os.environ["MASTER_USER"]
MASTER_PASSWORD_HASH = os.environ["MASTER_PASSWORD_HASH"]

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ["FLASK_SECRET_KEY"]
app.config.update(
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax"
)
app.wsgi_app = ProxyFix(
    app.wsgi_app, x_for=1, x_proto=1, x_host=0, x_port=0, x_prefix=0
)


db = Database("roster.db")
scheduler = Scheduler(db)

# Initialize default data
def init_default_data():
    """Create default users, shifts, and categories if not exists."""
    # Default admin user
    #TODO: no default users. all users are made up on the spot from MASTER_USER.
    #TODO: implement adding users logic (signup.html)
    if not db.getUser("christian hammer"):
        db.createUser("christian hammer", hash_password("christian_not?_"), Database.User.UserType.ADMIN)

    # Default shifts
    shifts = db.getShifts()
    if not shifts and config.get('default_shifts'):
        for shift in config['default_shifts']:
            db.createShift(shift['name'], shift['start'], shift['end'],
                        Database.Shift.ShiftType.UNDEFINED,
                        Database.Shift.ShiftDayType.BOTH)

init_default_data()


# Template helper functions
def get_weekday(year, month, day):
    """Get weekday abbreviation for a date."""
    return calendar.day_abbr[date(year, month, day).weekday()]


def get_cell(worker: Database.Worker, year, month, day, schedule: Database.Schedule):
    """Get schedule cell for a worker on a given day."""
    worker_schedule = schedule.getEntriesBy(worker.id)
    date_str = date(year, month, day).isoformat()
    return worker_schedule.get(date_str)

def get_cell_status(worker: Database.Worker, year, month, day, schedule):
    """Get status class for a schedule cell."""
    cell = get_cell(worker, year, month, day, schedule)
    return str(cell.type).lower().replace(' ', '-') if cell else ''

def get_worker_shifts(worker: Database.Worker):
    return worker.getShifts(db.conn.cursor())


app.jinja_env.add_extension("jinja2.ext.loopcontrols")
# Register helper functions with Jinja2
app.jinja_env.globals['get_weekday'] = get_weekday
app.jinja_env.globals['get_cell'] = get_cell
app.jinja_env.globals['get_cell_status'] = get_cell_status
app.jinja_env.globals['get_worker_shifts'] = get_worker_shifts


# Authentication helpers
def login_required(f):
    """Decorator to require login."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


# Routes
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        if username == MASTER_USER and verify_password(password, MASTER_PASSWORD_HASH):
            session.clear()
            session['user_id'] = 0
            session['username'] = MASTER_USER
            session['is_admin'] = True
            session['is_masterAdmin'] = True
            session['language'] = (request.accept_languages.best_match(SUPPORTED_LANGUAGES) or DEFAULT_LANGUAGE)
            session['token'] = generate_session_token()
            session.permanent = True
            return redirect(url_for('roster'))

        user = db.getUser(username)
        if user and verify_password(password, user.passwordHash):
            session.clear()
            session['user_id'] = user.id
            session['username'] = user.username
            session['is_admin'] = user.type == Database.User.UserType.ADMIN
            session['is_masterAdmin'] = False
            session['language'] = (request.accept_languages.best_match(SUPPORTED_LANGUAGES) or DEFAULT_LANGUAGE)
            session['token'] = generate_session_token()
            session.permanent = True
            return redirect(url_for('roster'))
        else:
            flash('Invalid username or password', 'error')

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

#TODO: check if schedule shows missing staffingRequirement when a worker is deleted
#TODO: need rework
@app.route('/')
@login_required
def roster():
    """Main roster view - Excel-like interface."""
    year = request.args.get('year', date.today().year, type=int)
    month = request.args.get('month', date.today().month, type=int)

    workers = db.getWorkers()
    schedule = db.getSchedule(year, month)
    shifts = db.getShifts()

    # Calculate validation status
    validation = scheduler.validateSchedule(year, month)

    # Calculate days in month
    _, days_in_month = calendar.monthrange(year, month)

    return render_template('roster.html',
                           workers=workers,
                           schedule=schedule,
                           year=year,
                           month=month,
                           validation=validation,
                           days_in_month=days_in_month,
                           shifts=shifts,
                           languages=SUPPORTED_LANGUAGES,
                           today=date.today())


@app.route('/workers')
@login_required
def workers():
    """Worker management page."""
    workers = db.getWorkers()
    shifts = db.getShifts()
    categories = db.getCategories()

    return render_template('workers.html',
                           workers=workers,
                           shifts=shifts,
                           absenceValues=[DayType.SICK, DayType.VACATION, DayType.SPECIAL_VACATION],
                           categories=categories)


@app.route('/settings')
@login_required
def settings():
    """Settings page for shifts, categories, and staffing requirements."""
    shifts = db.getShifts()
    categories = db.getCategories()
    staffing = db.getStaffingRequirements()
    shiftTypeCounts = Counter(shift.shiftType for shift in shifts)

    # Ensure every enum member exists, including types with zero shifts
    shiftTypeCounts = {
        shiftType: shiftTypeCounts.get(shiftType, 0)
        for shiftType in Database.Shift.ShiftType
    }

    #TODO: find a less messy grouping of data
    return render_template('settings.html',
                           shifts=shifts,
                           ShiftType=Database.Shift.ShiftType,
                           shiftTypeCounts=shiftTypeCounts,
                           ShiftDayType=Database.Shift.ShiftDayType,

                           categories=categories,

                           staffing=staffing)

#TODO: complete language change in all templates
@app.route('/set-language/<language>')
@login_required
def set_language(language: str):
    if language in SUPPORTED_LANGUAGES:
        session["language"] = language
    return redirect(url_for('roster'))



@app.route('/api/workers', methods=['GET'])
@login_required
def get_workers_api():
    workers = db.getWorkers()
    return jsonify([{'id': w.id, 'name': w.name, 'employeeNumber': w.employeeNumber, 'workerCategoryId': w.workerCategoryId} for w in workers])


@app.route('/api/workers', methods=['POST'])
@login_required
def create_worker_api():
    data = request.json
    worker_id = db.createWorker(
        employeeNumber=data.get('employeeNumber', 0),
        name=data['name'],
        workerCategoryId=data['categoryId']
    )
    return jsonify({'id': worker_id if worker_id else -1}), 201


@app.route('/api/workers/<int:worker_id>', methods=['PUT'])
@login_required
def update_worker_api(worker_id):
    data = request.json
    result = db.updateWorker(worker_id, **data)
    return jsonify({'success': result})


@app.route('/api/workers/<int:worker_id>', methods=['DELETE'])
@login_required
def delete_worker_api(worker_id):
    result = db.deleteWorker(worker_id)
    return jsonify({'success': result})


@app.route('/api/workers/<int:worker_id>/shifts', methods=['POST'])
@login_required
def add_worker_shift_api(worker_id):
    data = request.json
    result = db.addWorkerShift(
        worker_id,
        data['shiftId']
    )
    return jsonify({'success': result})


@app.route('/api/workers/<int:worker_id>/shifts/<int:shift_id>', methods=['DELETE'])
@login_required
def remove_worker_shift_api(worker_id, shift_id):
    result = db.removeWorkerShift(worker_id, shift_id)
    return jsonify({'success': result})


@app.route('/api/workers/<int:worker_id>/shifts/<int:shift_id>', methods=['PUT'])
@login_required
def update_worker_shift_api(worker_id, shift_id):
    data = request.json
    result = db.updateWorkerShift(
        worker_id,
        shift_id,
        data.get('force', False),
        data.get('preferred', False)
    )
    return jsonify({'success': result})


@app.route('/api/workers/<int:worker_id>/absences', methods=['GET'])
@login_required
def get_worker_absences_api(worker_id):
    """
    Get the grouped planned absences (sick, vacation, special vacation) of a worker.<br>

    :param: :from: Optional query parameter 'from' (ISO date) limits the result to absence days
    on or after that date (e.g. today for upcoming absences only).
    """
    fromDate = None
    fromParam = request.args.get('from')
    if fromParam:
        try:
            fromDate = date.fromisoformat(fromParam)
        except ValueError:
            return jsonify({'success': False, 'error': 'invalid date'}), 400

    return jsonify({'absences': scheduler.getWorkerAbsences(worker_id, fromDate)})


#TODO: move into a centralized file for all constant values
# absence types accepted by the absence endpoint
ABSENCE_TYPES = [DayType.SICK, DayType.VACATION, DayType.SPECIAL_VACATION]

@app.route('/api/workers/<int:worker_id>/absence', methods=['POST'])
@login_required
def set_absence_api(worker_id):
    """
    Add planned absences (sick, vacation, special vacation) to the schedule table.
    1. sick days may be set on any day of the week.
    2. vacation/special_vacation must only be workdays: weekends are stripped from
       the chosen range and only workdays within it are added as vacation days.
    3. all added absence days have overrideBy = USER.
    4. for vacation/special_vacation the weekends + dayoff buffer returned by
       Scheduler.calculateDayoffsForVacation() are added as dayoffs with
       overrideBy = DAYOFF_VACATION, without overwriting entries already set by the user.
    """
    data = request.json
    try:
        absenceType =  DayType(int(data.get('type')))
        start = date.fromisoformat(data['start'])
        end = date.fromisoformat(data['end'])
    except (KeyError, TypeError, ValueError):
        return jsonify({'success': False, 'error': 'invalid absence data'}), 400

    if absenceType not in ABSENCE_TYPES:
        return jsonify({'success': False, 'error': 'unknown absence type'}), 400
    if end < start:
        return jsonify({'success': False, 'error': 'end date is before start date'}), 400
    if db.getWorker(worker_id) is None:
        return jsonify({'success': False, 'error': 'worker not found'}), 404

    days: List[date] = []
    current = start
    while current <= end:
        days.append(current)
        current += timedelta(days=1)

    # sick can be set on any day; vacation/special vacation only on workdays
    absenceDays = days if absenceType == DayType.SICK else [d for d in days if d.weekday() < 5]

    for day in absenceDays:
        db.setScheduleEntry(worker_id, day.isoformat(), absenceType, None,
                            Database.Schedule.OverrideBy.USER)

    dayoffCount = 0
    if absenceType != DayType.SICK:
        for day in Scheduler.calculateDayoffsForVacation(absenceDays):
            existing = db.getScheduleEntry(worker_id, day.isoformat())
            # never overwrite entries already set by the user (vacation, sick, forced shifts)
            if existing and existing.overrideBy == Database.Schedule.OverrideBy.USER:
                continue
            db.setScheduleEntry(worker_id, day.isoformat(), DayType.OFF, None,
                                Database.Schedule.OverrideBy.DAYOFF_VACATION)
            dayoffCount += 1

    return jsonify({'success': True, 'absenceDays': len(absenceDays), 'dayoffs': dayoffCount})


@app.route('/api/workers/<int:worker_id>/absence', methods=['DELETE'])
@login_required
def delete_absence_api(worker_id):
    """Delete planned absences (sick, vacation, special vacation) of a worker within a date range."""
    data = request.json
    try:
        absenceType = DayType(int(data.get('type')))
        start = date.fromisoformat(data['start'])
        end = date.fromisoformat(data['end'])
    except (KeyError, TypeError, ValueError):
        return jsonify({'success': False, 'error': 'invalid absence data'}), 400

    if absenceType not in ABSENCE_TYPES:
        return jsonify({'success': False, 'error': 'unknown absence type'}), 400
    if end < start:
        return jsonify({'success': False, 'error': 'end date is before start date'}), 400
    if db.getWorker(worker_id) is None:
        return jsonify({'success': False, 'error': 'worker not found'}), 404

    deletedCount = db.deleteScheduleEntries(worker_id, absenceType, start, end)
    return jsonify({'success': True, 'deleted': deletedCount})


@app.route('/api/schedule', methods=['POST'])
@login_required
def set_schedule_api():
    data = request.json

    workerId = data.get('workerId')
    dateStr = data.get('date')
    if workerId is None or not dateStr:
        return jsonify({'success': False, 'error': 'workerId and date are required'}), 400
    if db.getWorker(workerId) is None:
        return jsonify({'success': False, 'error': 'worker not found'}), 404
    try:
        date.fromisoformat(dateStr)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': 'invalid date'}), 400

    try:
        dayType = DayType(int(data.get('type', DayType.WORKING)))
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': 'invalid type'}), 400

    try:
        overrideBy = Database.Schedule.OverrideBy(int(data.get('overrideBy', Database.Schedule.OverrideBy.NONE)))
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': 'invalid overrideBy'}), 400

    success = db.setScheduleEntry(workerId, dateStr, dayType, data.get('shiftId'), overrideBy)
    return jsonify({'success': success})


@app.route('/api/schedule/calculate', methods=['POST'])
@login_required
def calculate_schedule_api():
    data = request.json
    year = data.get('year', date.today().year)
    month = data.get('month', date.today().month)

    results = scheduler.generateSchedule(year, month)

    # Convert to serializable format
    results_serializable = {str(k): v for k, v in results.items()}

    return jsonify({'results': results_serializable})


@app.route('/api/shifts', methods=['GET'])
@login_required
def get_shifts_api():
    shifts = db.getShifts()
    return jsonify([{'id': s.id,
                     'name': s.name,
                     'startTime': s.startTime,
                     'endTime': s.endTime,
                     'shiftType': s.shiftType,
                     'shiftTypeDay': s.dayType} for s in shifts])


@app.route('/api/shifts', methods=['POST'])
@login_required
def create_shift_api():
    data = request.json
    shiftId = db.createShift(data['name'],
                             data['startTime'],
                             data['endTime'],
                             #TODO: make sure they are received as int
                             Database.Shift.ShiftType(data['shiftType']),
                             Database.Shift.ShiftDayType(data['shiftDayType']))
    return jsonify({'id': shiftId}), 201


@app.route('/api/shifts/<int:shift_id>', methods=['PUT'])
@login_required
def update_shift_api(shift_id):
    data = request.json
    result = db.updateShift(shift_id, data['name'], data['startTime'], data['endTime'],
                   #TODO: make sure they are received as int
                   Database.Shift.ShiftType(data['shiftType']),
                   Database.Shift.ShiftDayType(data['shiftDayType']))
    return jsonify({'success': result})


@app.route('/api/shifts/<int:shift_id>', methods=['DELETE'])
@login_required
def delete_shift_api(shift_id):
    result = db.deleteShift(shift_id)
    return jsonify({'success': result})


@app.route('/api/categories', methods=['GET'])
@login_required
def get_categories_api():
    categories = db.getCategories()
    return jsonify([{'id': c.id, 'name': c.name, 'hours': c.hours, 'perWeek': c.perWeek} for c in categories])


@app.route('/api/categories', methods=['POST'])
@login_required
def create_category_api():
    data = request.json
    category_id = db.createCategory(data['name'], data['hours'], data.get('perWeek', True))
    return jsonify({'id': category_id if category_id else -1}), 201


@app.route('/api/categories/<int:category_id>', methods=['PUT'])
@login_required
def update_category_api(category_id):
    data = request.json
    result = db.updateCategory(category_id, data['name'], data['hours'], data['perWeek'])
    return jsonify({'success': result, 'perWeek': data['perWeek'], 'type': str(type(data['perWeek']))})


@app.route('/api/categories/<int:category_id>', methods=['DELETE'])
@login_required
def delete_category_api(category_id):
    # a category still used by workers cannot be deleted
    if db.categoryInUse(category_id):
        return jsonify({'success': False, 'error': 'Category is used by workers and cannot be deleted.'})
    result = db.deleteCategory(category_id)
    return jsonify({'success': result})


@app.route('/api/staffing', methods=['POST'])
@login_required
def set_staffing_api():
    data = request.json
    result = db.setStaffingRequirement(Database.Shift.ShiftType(data['shiftType']), data['workersNeeded'])
    return jsonify({'success': result})







@app.route("/testing")
@login_required
def testing():
    return {
        "host": request.host,
        "host_url": request.host_url,
        "endpoint": request.endpoint,
        "url_root": request.url_root,
        "remote_user": request.remote_user,
        "remote_addr": request.remote_addr,
        "accept_languages": request.headers.get("Accept-Language"),
        "preferred_language": request.accept_languages.best_match(SUPPORTED_LANGUAGES)
    }

def create_app():
    app.run(
        host=config["server"]["host"],
        port=config["server"]["port"],
        debug=False
    )


if __name__ == "__main__":
    create_app()
