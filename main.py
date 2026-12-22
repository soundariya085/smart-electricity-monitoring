from fastapi import FastAPI,Form,Request
from pydantic import BaseModel,Field
from fastapi.responses import FileResponse,RedirectResponse
from fastapi.templating import Jinja2Templates
import pymysql
import os
from datetime import date
from email_service import send_email
from fastapi.staticfiles import StaticFiles

app=FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates=Jinja2Templates(directory="templates")
def getConnection():
    return pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", "YOUR_LOCAL_MYSQL_PASSWORD"),
        database=os.getenv("DB_NAME", "electricity"),
        port=int(os.getenv("DB_PORT", 3306)),
        cursorclass=pymysql.cursors.DictCursor
    )


class User(BaseModel):
    name: str = Field(min_length=3, max_length=50)
    email: str
    password: str = Field(min_length=8)

@app.get("/register")
def register_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context={"request": request}
    )
class Register(BaseModel):
    name: str
    email: str
    password: str
@app.post("/register")
def register(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...)
):
    con = getConnection()
    c = con.cursor()

    data = Register(name=name, email=email, password=password)

    # Check whether email already exists
    q = "SELECT * FROM users WHERE email = %s"
    c.execute(q, (data.email,))
    user = c.fetchone()

    if user:
        c.close()
        con.close()

        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={
                "request": request,
                "message": "Email already registered. Please use another email."
            },
            status_code=400
        )

    
    q = "INSERT INTO users(name,email,password) VALUES(%s,%s,%s)"
    v = (data.name, data.email, data.password)

    c.execute(q, v)
    con.commit()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "request": request,
            "message": "Registration Successful! Please Login."
        }
    )
class Login(BaseModel):
    email: str
    password: str

@app.get("/login")
def login_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"request": request}
    )

@app.get("/")
def home(request: Request, user_id: int = None):

    if user_id is None:
        return RedirectResponse(url="/login", status_code=303)

    con = getConnection()
    c = con.cursor()
    
    q = "SELECT * FROM users WHERE user_id = %s"
    c.execute(q, (user_id,))
    user = c.fetchone()

    q = """
        SELECT * FROM meters
        WHERE user_id = %s AND status = 'Active'
    """
    c.execute(q, (user_id,))
    meters = c.fetchall()
    total_meters = len(meters)

    q = """
    select r.reading_value, r.reading_date, m.meter_no
    from readings r
    join meters m on r.meter_id = m.meter_id
    where m.user_id = %s
    order by r.reading_date desc
    limit 1
    """
    c.execute(q, (user_id,))
    latest_reading = c.fetchone() 

    daily_consumption = 0

    if latest_reading:
        q = """
            select reading_value
            from readings
            where meter_id = (
                select meter_id from meters
                where meter_no = %s and user_id = %s
            )
            and reading_date < %s
            order by reading_date desc
            limit 1
        """

        c.execute(q, (
            latest_reading["meter_no"],
            user_id,
            latest_reading["reading_date"]
        ))

        previous_reading = c.fetchone()

        if previous_reading:
            daily_consumption = (
                latest_reading["reading_value"] -
                previous_reading["reading_value"]
            )
    monthly_consumption = 0

    if latest_reading:
        q = """
            select r.reading_value
            from readings r
            join meters m on r.meter_id = m.meter_id
            where m.user_id = %s
            and m.meter_no = %s
            and month(r.reading_date) = month(%s)
            and year(r.reading_date) = year(%s)
            order by r.reading_date
        """

        c.execute(q, (
            user_id,
            latest_reading["meter_no"],
            latest_reading["reading_date"],
            latest_reading["reading_date"]
        ))

        monthly_readings = c.fetchall()

        if len(monthly_readings) >= 2:
            monthly_consumption = (
                monthly_readings[-1]["reading_value"] -
                monthly_readings[0]["reading_value"]
            )
    q = """
    select alert_type, message, alert_date, email_status
    from alerts
    where user_id = %s
    order by alert_date desc
    limit 5
    """
    c.execute(q, (user_id,))
    recent_alerts = c.fetchall()
    c.close()
    con.close()

    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "request": request,
            "name": user["name"],
            "user_id": user_id,
            "meters": meters,
            "total_meters": total_meters,
            "latest_reading": latest_reading,
            "daily_consumption": daily_consumption,
            "monthly_consumption": monthly_consumption,
            "recent_alerts": recent_alerts
        }
    )
@app.post("/login")
def login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...)
):
    con = getConnection()
    c = con.cursor()

    data = Login(email=email, password=password)

    q = "select * from users where email=%s"
    c.execute(q, (data.email,))

    user = c.fetchone()

    c.close()
    con.close()

    if user is None:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"request": request, "message": "Invalid Email"}
        )

    if user["password"] == data.password:
        return RedirectResponse(
        url=f"/?user_id={user['user_id']}",
        status_code=303
    )
    else:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"request": request, "message": "Invalid Password"}
        )
class Meter(BaseModel):
    user_id: int
    meter_no: str
    location: str
@app.get("/add-meter")
def add_meter_page(request: Request, user_id: int):
    return templates.TemplateResponse(
        request=request,
        name="add_meter.html",
        context={
            "request": request,
            "user_id": user_id
        }
    )
@app.post("/add-meter")
def add_meter_form(
    user_id: int = Form(...),
    meter_no: str = Form(...),
    location: str = Form(...)
):
    meter = Meter(
        user_id=user_id,
        meter_no=meter_no,
        location=location
    )
    con = getConnection()
    c = con.cursor()
    q = "insert into meters(user_id,meter_no,location) values(%s,%s,%s)"
    v = (meter.user_id, meter.meter_no, meter.location)
    c.execute(q, v)
    con.commit()
    c.close()
    con.close()
    return RedirectResponse(
        url=f"/?user_id={user_id}",
        status_code=303
    )
@app.post("/meters")
def add_meter(meter: Meter):
    con = getConnection()
    c = con.cursor()

    q = "insert into meters(user_id,meter_no,location) values(%s,%s,%s)"
    v = (meter.user_id, meter.meter_no, meter.location)

    c.execute(q, v)
    con.commit()

    c.close()
    con.close()

    return {"message": "Meter Registered Successfully"}
@app.post("/add-reading")
def add_reading_form(
    request: Request,
    user_id: int = Form(...),
    meter_id: int = Form(...),
    reading_value: float = Form(...),
    reading_date: date = Form(...)
):
    con = getConnection()
    c = con.cursor()

    q = """
    SELECT * FROM meters
    WHERE meter_id = %s
    AND user_id = %s
    AND status = 'Active'
    """
    c.execute(q, (meter_id, user_id))
    meter = c.fetchone()

    c.close()
    con.close()

    if meter is None:
        return templates.TemplateResponse(
            request=request,
            name="result.html",
            context={
                "request": request,
                "message": "Invalid Meter",
                "details": "Please select a valid meter.",
                "user_id": user_id
            }
        )

    reading = Reading(
        meter_id=meter_id,
        reading_value=reading_value,
        reading_date=reading_date
    )

    result = add_reading(reading)

    details = ""

    for key, value in result.items():
        if key != "message":
            details += f"{key.replace('_', ' ').title()}: {value} "

    return templates.TemplateResponse(
        request=request,
        name="result.html",
        context={
            "request": request,
            "message": result.get("message", "Reading Submitted"),
            "details": details,
            "user_id": user_id
        }
    )
@app.get("/add-reading")
def add_reading_page(request: Request, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = "select * from meters where user_id=%s"
    c.execute(q, (user_id,))

    meters = c.fetchall()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="add_reading.html",
        context={
            "request": request,
            "user_id": user_id,
            "meters": meters
        }
    )
@app.get("/meters-page")
def meters_page(request: Request, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = """
        SELECT * FROM meters
        WHERE user_id = %s AND status = 'Active'
    """
    c.execute(q, (user_id,))
    meters = c.fetchall()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="meters.html",
        context={
            "request": request,
            "user_id": user_id,
            "meters": meters
        }
    )
@app.get("/readings-page")
def readings_page(request: Request, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = """
        SELECT r.reading_id, r.reading_value,
               r.reading_date, m.meter_no, m.location
        FROM readings r
        JOIN meters m ON r.meter_id = m.meter_id
        WHERE m.user_id = %s AND m.status = 'Active'
        ORDER BY r.reading_date DESC
    """

    c.execute(q, (user_id,))
    readings = c.fetchall()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="readings.html",
        context={
            "request": request,
            "user_id": user_id,
            "readings": readings
        }
    )
@app.get("/alerts-page")
def alerts_page(request: Request, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = """
        SELECT * FROM alerts
        WHERE user_id = %s
        ORDER BY alert_date DESC
    """

    c.execute(q, (user_id,))
    alerts = c.fetchall()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="alerts.html",
        context={
            "request": request,
            "user_id": user_id,
            "alerts": alerts
        }
    )
@app.get("/meters")
def view_meters(user_id: int):
    con = getConnection()
    c = con.cursor()

    q = "select * from meters where user_id=%s"
    c.execute(q, (user_id,))

    data = c.fetchall()

    c.close()
    con.close()

    return {"meters": data}
@app.get("/meters/{meter_id}")
def view_single_meter(meter_id: int):
    con = getConnection()
    c = con.cursor()

    q = "select * from meters where meter_id=%s"
    c.execute(q, (meter_id,))

    data = c.fetchone()

    c.close()
    con.close()

    if data is None:
        return {"message": "Meter Not Found"}

    return {"meter": data}
class UpdateMeter(BaseModel):
    meter_no: str
    location: str

@app.put("/meters/{meter_id}")
def update_meter(meter_id: int, meter: UpdateMeter):
    con = getConnection()
    c = con.cursor()

    q = "update meters set meter_no=%s, location=%s where meter_id=%s"
    v = (meter.meter_no, meter.location, meter_id)

    c.execute(q, v)
    con.commit()
    count=c.rowcount
    c.close()
    con.close()

    if count == 0:
        return {"message": "Meter Not Found"}

    return {"message": "Meter Updated Successfully"}
@app.delete("/meters/{meter_id}")
def delete_meter(meter_id: int):
    con = getConnection()
    c = con.cursor()

    q = "delete from meters where meter_id=%s"
    c.execute(q, (meter_id,))
    con.commit()

    count = c.rowcount

    c.close()
    con.close()

    if count == 0:
        return {"message": "Meter Not Found"}

    return {"message": "Meter Deleted Successfully"}
@app.get("/add-meter-page")
def add_meter_page(request: Request, user_id: int):

    return templates.TemplateResponse(
        request=request,
        name="add_meter.html",
        context={
            "user_id": user_id
        }
    )
@app.get("/manage-meters")
def manage_meters(request: Request, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = """
    SELECT * FROM meters
    WHERE user_id = %s AND status = 'Active'
    """
    c.execute(q, (user_id,))
    meters = c.fetchall()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="manage_meters.html",
        context={
            "request": request,
            "meters": meters,
            "user_id": user_id
        }
    )
@app.get("/edit-meter-page")
def edit_meter_page(request: Request, meter_id: int, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = "SELECT * FROM meters WHERE meter_id=%s AND user_id=%s"
    c.execute(q, (meter_id, user_id))
    meter = c.fetchone()

    c.close()
    con.close()

    if meter is None:
        return {"message": "Meter Not Found"}

    return templates.TemplateResponse(
        request=request,
        name="edit_meter.html",
        context={
            "request": request,
            "meter": meter,
            "user_id": user_id
        }
    )
@app.post("/edit-meter-page")
def update_meter_page(
    meter_id: int = Form(...),
    user_id: int = Form(...),
    meter_no: str = Form(...),
    location: str = Form(...)
):

    con = getConnection()
    c = con.cursor()

    q = """
        UPDATE meters
        SET meter_no=%s, location=%s
        WHERE meter_id=%s AND user_id=%s
    """

    c.execute(q, (meter_no, location, meter_id, user_id))
    con.commit()

    updated = c.rowcount

    c.close()
    con.close()

    if updated == 0:
        return {"message": "Meter Not Found or No Changes Made"}

    return RedirectResponse(
        url=f"/manage-meters?user_id={user_id}",
        status_code=303
    )
@app.post("/delete-meter-page")
def delete_meter_page(
    meter_id: int = Form(...),
    user_id: int = Form(...)
):
    con = getConnection()
    c = con.cursor()

    q = """
        UPDATE meters
        SET status = 'Inactive'
        WHERE meter_id = %s AND user_id = %s
    """

    c.execute(q, (meter_id, user_id))
    con.commit()

    deleted = c.rowcount

    c.close()
    con.close()

    if deleted == 0:
        return {"message": "Meter Not Found"}

    return RedirectResponse(
        url=f"/manage-meters?user_id={user_id}",
        status_code=303
    )
class Reading(BaseModel):
    meter_id: int = Field(gt=0)
    reading_value: float = Field(gt=0)
    reading_date: date


@app.post("/readings")
def add_reading(reading: Reading):

    con = getConnection()
    c = con.cursor()

    try:
        q = "select reading_value,reading_date from readings where meter_id=%s order by reading_date desc limit 1"
        c.execute(q, (reading.meter_id,))
        previous = c.fetchone()

        if previous is not None:
            if reading.reading_value < previous["reading_value"]:
                return {"message": "New reading cannot be less than previous reading"}

            if reading.reading_date <= previous["reading_date"]:
                return {"message": "Reading date must be after previous reading date"}

        
        q = "insert into readings(meter_id,reading_value,reading_date) values(%s,%s,%s)"
        v = (reading.meter_id, reading.reading_value, reading.reading_date)

        c.execute(q, v)
        con.commit()


        q = "select user_id from meters where meter_id=%s"
        c.execute(q, (reading.meter_id,))
        user = c.fetchone()

        if user is None:
            return {"message": "Meter Not Found"}

        user_id = user["user_id"]

        q = "select email from users where user_id=%s"
        c.execute(q, (user_id,))
        user_email = c.fetchone()["email"]

        
        q = "select daily_limit,monthly_limit from settings where user_id=%s"
        c.execute(q, (user_id,))
        settings = c.fetchone()

        if settings is None:
            return {"message": "Reading Added. Consumption Settings Not Found"}

        
        q = "select reading_value,reading_date from readings where meter_id=%s order by reading_date"
        c.execute(q, (reading.meter_id,))
        data = c.fetchall()

        if len(data) < 2:
            return {"message": "Reading Added Successfully. Add another reading to calculate consumption"}
        daily_units = data[-1]["reading_value"] - data[-2]["reading_value"]
        monthly_units = 0

        for i in range(1, len(data)):
            current_date = data[i]["reading_date"]

            if current_date.month == reading.reading_date.month and current_date.year == reading.reading_date.year:
                units = data[i]["reading_value"] - data[i-1]["reading_value"]
                monthly_units = monthly_units + units
        if daily_units > settings["daily_limit"]:

            message = "Daily consumption exceeded. Used " + str(daily_units) + " units."

            q = "insert into alerts(user_id,alert_type,message) values(%s,%s,%s)"
            v = (user_id, "Daily Limit Exceeded", message)
            c.execute(q, v)
            alert_id = c.lastrowid
            con.commit()
            try:
                send_email(user_email, "Daily Electricity Alert", message)

                q = "update alerts set email_status='Sent' where alert_id=%s"
                c.execute(q, (alert_id,))

            except Exception:
                q = "update alerts set email_status='Failed' where alert_id=%s"
                c.execute(q, (alert_id,))

 
        if monthly_units > settings["monthly_limit"]:

            message = "Monthly consumption exceeded. Used " + str(monthly_units) + " units."

            q = "insert into alerts(user_id,alert_type,message) values(%s,%s,%s)"
            v = (user_id, "Monthly Limit Exceeded", message)
            c.execute(q, v)
            alert_id = c.lastrowid
            con.commit()

            try:
                send_email(user_email, "Monthly Electricity Alert", message)

                q = "update alerts set email_status='Sent' where alert_id=%s"
                c.execute(q, (alert_id,))

            except Exception:
                q = "update alerts set email_status='Failed' where alert_id=%s"
                c.execute(q, (alert_id,))

        con.commit()

        return {
            "message": "Reading Added Successfully",
            "daily_consumption": daily_units,
            "monthly_consumption": monthly_units
        }

    finally:
        c.close()
        con.close()

@app.get("/reading-history")
def reading_history(request: Request, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = """
        select m.meter_no, r.reading_value, r.reading_date
        from readings r
        join meters m on r.meter_id = m.meter_id
        where m.user_id = %s
        order by r.reading_date desc
    """

    c.execute(q, (user_id,))
    readings = c.fetchall()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="view_readings.html",
        context={
            "request": request,
            "readings": readings,
            "user_id": user_id
        }
    )
@app.get("/readings")
def view_readings(meter_id: int):
    con = getConnection()
    c = con.cursor()

    q = "select * from readings where meter_id=%s"
    c.execute(q, (meter_id,))
    data = c.fetchall()

    c.close()
    con.close()

    return {"readings": data}

@app.get("/consumption/daily")
def daily_consumption(meter_id: int):

    con = getConnection()
    c = con.cursor()

    q = "select reading_value, reading_date from readings where meter_id=%s order by reading_date"
    c.execute(q, (meter_id,))
    data = c.fetchall()

    c.close()
    con.close()

    result = []

    for i in range(1, len(data)):
        units = data[i]["reading_value"] - data[i-1]["reading_value"]

        result.append({
            "date": data[i]["reading_date"],
            "consumed_units": units
        })

    return {"daily_consumption": result}

@app.get("/consumption/monthly")
def monthly_consumption(meter_id: int, month: int, year: int):

    con = getConnection()
    c = con.cursor()

    q = "select reading_value, reading_date from readings where meter_id=%s order by reading_date"
    c.execute(q, (meter_id,))
    data = c.fetchall()

    c.close()
    con.close()

    total = 0

    for i in range(1, len(data)):
        current_date = data[i]["reading_date"]

        if current_date.month == month and current_date.year == year:
            units = data[i]["reading_value"] - data[i-1]["reading_value"]
            total = total + units

    return {
        "meter_id": meter_id,
        "month": month,
        "year": year,
        "total_consumption": total
    }

class Settings(BaseModel):
    user_id: int = Field(gt=0)
    daily_limit: float = Field(gt=0)
    monthly_limit: float = Field(gt=0)

@app.post("/settings")
def add_settings(data: Settings):

    con = getConnection()
    c = con.cursor()

    q = "insert into settings(user_id,daily_limit,monthly_limit) values(%s,%s,%s)"
    v = (data.user_id, data.daily_limit, data.monthly_limit)

    c.execute(q, v)
    con.commit()

    c.close()
    con.close()

    return {"message": "Consumption Settings Saved Successfully"}

@app.get("/settings")
def view_settings(user_id: int):

    con = getConnection()
    c = con.cursor()

    q = "select * from settings where user_id=%s"
    c.execute(q, (user_id,))
    data = c.fetchone()

    c.close()
    con.close()

    if data is None:
        return {"message": "Settings Not Found"}

    return {"settings": data}
@app.get("/settings-page")
def settings_page(request: Request, user_id: int,success: int = 0):

    con = getConnection()
    c = con.cursor()

    q = "SELECT * FROM settings WHERE user_id = %s"
    c.execute(q, (user_id,))
    settings = c.fetchone()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={
            "user_id": user_id,
            "settings": settings,
            "success": success
        }
    )
@app.post("/save-settings-page")
def save_settings_page(
    user_id: int = Form(...),
    daily_limit: float = Form(...),
    monthly_limit: float = Form(...)
):

    con = getConnection()
    c = con.cursor()

    q = "SELECT * FROM settings WHERE user_id = %s"
    c.execute(q, (user_id,))
    existing = c.fetchone()

    if existing:
        q = """
            UPDATE settings
            SET daily_limit = %s, monthly_limit = %s
            WHERE user_id = %s
        """
        c.execute(q, (daily_limit, monthly_limit, user_id))

    else:
        q = """
            INSERT INTO settings (user_id, daily_limit, monthly_limit)
            VALUES (%s, %s, %s)
        """
        c.execute(q, (user_id, daily_limit, monthly_limit))

    con.commit()

    c.close()
    con.close()

    return RedirectResponse(
        url=f"/settings-page?user_id={user_id}&success=1",
        status_code=303
)
@app.put("/settings/{user_id}")
def update_settings(user_id: int, data: Settings):

    con = getConnection()
    c = con.cursor()

    q = "update settings set daily_limit=%s, monthly_limit=%s where user_id=%s"
    v = (data.daily_limit, data.monthly_limit, user_id)

    c.execute(q, v)
    con.commit()

    count = c.rowcount

    c.close()
    con.close()

    if count == 0:
        return {"message": "Settings Not Found"}

    return {"message": "Settings Updated Successfully"}

@app.get("/alerts")
def view_alerts(user_id: int):

    con = getConnection()
    c = con.cursor()

    q = "select * from alerts where user_id=%s order by alert_date desc"
    c.execute(q, (user_id,))
    data = c.fetchall()

    c.close()
    con.close()

    return {"alerts": data}

@app.delete("/alerts/{alert_id}")
def delete_alert(alert_id: int):

    con = getConnection()
    c = con.cursor()

    q = "delete from alerts where alert_id=%s"
    c.execute(q, (alert_id,))
    con.commit()

    count = c.rowcount

    c.close()
    con.close()

    if count == 0:
        return {"message": "Alert Not Found"}

    return {"message": "Alert Deleted Successfully"}

@app.put("/alerts/{alert_id}")
def mark_alert_read(alert_id: int):

    con = getConnection()
    c = con.cursor()

    q = "update alerts set is_read=1 where alert_id=%s"
    c.execute(q, (alert_id,))
    con.commit()

    count = c.rowcount

    c.close()
    con.close()

    if count == 0:
        return {"message": "Alert Not Found"}

    return {"message": "Alert Marked as Read"}

def calculate_bill(units):

    units = float(units)
    amount = 0

    if units <= 500:
        if units > 200:
            amount = amount + (units - 200) * 4.70

        if units > 400:
            amount = amount + (units - 400) * 1.60

    else:
        amount = 0

        if units > 100:
            amount = amount + min(units, 400) * 4.70 - 100 * 4.70

        if units > 400:
            amount = amount + min(units - 400, 100) * 6.30

        if units > 500:
            amount = amount + min(units - 500, 100) * 8.40

        if units > 600:
            amount = amount + min(units - 600, 200) * 9.45

        if units > 800:
            amount = amount + min(units - 800, 200) * 10.50

        if units > 1000:
            amount = amount + (units - 1000) * 11.55

    return round(amount, 2)

@app.get("/bill/estimate")
def bill_estimate(meter_id: int, start_date: date, end_date: date):

    if start_date >= end_date:
        return {"message": "Invalid Billing Period"}

    con = getConnection()
    c = con.cursor()

    try:
        q = """
            SELECT * FROM bill_history
            WHERE meter_id = %s
            AND billing_start = %s
            AND billing_end = %s
        """

        c.execute(q, (meter_id, start_date, end_date))
        existing_bill = c.fetchone()

        if existing_bill:
            return {
                "message": "Bill Already Estimated",
                "details": "This billing period already exists in bill history."
            }
        q = """
            SELECT reading_value, reading_date
            FROM readings
            WHERE meter_id = %s AND reading_date <= %s
            ORDER BY reading_date DESC
            LIMIT 1
        """
        c.execute(q, (meter_id, start_date))
        opening = c.fetchone()

        q = """
            SELECT reading_value, reading_date
            FROM readings
            WHERE meter_id = %s AND reading_date <= %s
            ORDER BY reading_date DESC
            LIMIT 1
        """
        c.execute(q, (meter_id, end_date))
        closing = c.fetchone()

        if opening is None:
            return {"message": "No opening meter reading found for the selected start date."}

        if closing is None:
             return {"message": "No closing meter reading found for the selected end date."}

        if opening["reading_date"] == closing["reading_date"]:
            return {"message": "No New Reading Found During Billing Period"}

        units = closing["reading_value"] - opening["reading_value"]

        if units < 0:
            return {"message": "Invalid Meter Readings"}

        amount = calculate_bill(units)

        q = """
            INSERT INTO bill_history
            (meter_id, billing_start, billing_end, total_units, estimated_bill)
            VALUES (%s, %s, %s, %s, %s)
        """

        v = (meter_id, start_date, end_date, units, amount)

        c.execute(q, v)
        con.commit()

        return {
            "meter_id": meter_id,
            "billing_start": start_date,
            "billing_end": end_date,
            "opening_reading": opening["reading_value"],
            "closing_reading": closing["reading_value"],
            "total_units": units,
            "estimated_bill": amount
        }

    finally:
        c.close()
        con.close()

@app.get("/bill/history")
def view_bill_history(meter_id: int):

    con = getConnection()
    c = con.cursor()

    q = "select * from bill_history where meter_id=%s order by created_at desc"
    c.execute(q, (meter_id,))
    data = c.fetchall()

    c.close()
    con.close()

    return {"bill_history": data}

@app.get("/bill-history-page")
def bill_history_page(request: Request, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = """
        select b.*, m.meter_no
        from bill_history b
        join meters m on b.meter_id = m.meter_id
        where m.user_id = %s
        order by b.created_at desc
    """

    c.execute(q, (user_id,))
    bills = c.fetchall()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="bill_history.html",
        context={
            "request": request,
            "bills": bills,
            "user_id": user_id
        }
    )
@app.get("/bill-estimate-page")
def bill_estimate_page(request: Request, user_id: int):

    con = getConnection()
    c = con.cursor()

    q = "SELECT * FROM meters WHERE user_id=%s"
    c.execute(q, (user_id,))
    meters = c.fetchall()

    c.close()
    con.close()

    return templates.TemplateResponse(
        request=request,
        name="bill_estimate.html",
        context={
            "request": request,
            "user_id": user_id,
            "meters": meters
        }
    )
@app.post("/bill-estimate-page")
def bill_estimate_form(
    request: Request,
    user_id: int = Form(...),
    meter_id: int = Form(...),
    start_date: date = Form(...),
    end_date: date = Form(...)
):

    con = getConnection()
    c = con.cursor()

    q = """
    SELECT * FROM meters
    WHERE meter_id = %s
    AND user_id = %s
    AND status = 'Active'
    """
    c.execute(q, (meter_id, user_id))
    meter = c.fetchone()

    c.close()
    con.close()

    if meter is None:
        return {"message": "Invalid Meter"}

    result = bill_estimate(meter_id, start_date, end_date)

    if "message" in result:
        return templates.TemplateResponse(
            request=request,
            name="bill_result.html",
            context={
                "request": request,
                "user_id": user_id,
                "message": result["message"],
                "details": result.get("details", "")
            }
        )

    return templates.TemplateResponse(
        request=request,
        name="bill_result.html",
        context={
            "request": request,
            "user_id": user_id,
            "message": "Bill Estimated Successfully",
            "bill": {
                "meter_no": meter["meter_no"],
                "billing_start": result["billing_start"],
                "billing_end": result["billing_end"],
                "opening_reading": result["opening_reading"],
                "closing_reading": result["closing_reading"],
                "total_units": result["total_units"],
                "estimated_bill": result["estimated_bill"]
            }
        }
    )
    
@app.post("/alerts/{alert_id}/retry")
def retry_alert_email(alert_id: int):

    con = getConnection()
    c = con.cursor()

    try:
        q = "select * from alerts where alert_id=%s"
        c.execute(q, (alert_id,))
        alert = c.fetchone()

        if alert is None:
            return {"message": "Alert Not Found"}

        if alert["email_status"] == "Sent":
            return {"message": "Email Already Sent"}

        q = "select email from users where user_id=%s"
        c.execute(q, (alert["user_id"],))
        user = c.fetchone()

        if user is None:
            return {"message": "User Not Found"}

        try:
            send_email(
                user["email"],
                alert["alert_type"],
                alert["message"]
            )

            q = "update alerts set email_status='Sent' where alert_id=%s"
            c.execute(q, (alert_id,))
            print("Rows Updated:", c.rowcount)
        
            con.commit()
            q = "select email_status from alerts where alert_id=%s"
            c.execute(q, (alert_id,))
            status = c.fetchone()
            print("Current Status:", status["email_status"])
            return {"message": "Email Sent Successfully"}

        except Exception:
            q = "update alerts set email_status='Failed' where alert_id=%s"
            c.execute(q, (alert_id,))
            con.commit()

            return {"message": "Email Sending Failed"}

    finally:
        c.close()
        con.close()
