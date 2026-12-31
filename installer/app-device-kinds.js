/* The kinds of devices offered first when one is added, in the words of a person. The one list: the "add device" page (add-device.html) reads it, and so does the installer's
   screen (installer/connect.py, which gets a copy of this file when the add-on is published). The object is pure JSON.
     name: what it is called   group: the heading it is listed under in the app   needs: what the person has to have at hand   propose: values put in the form ahead   installer: the installer add-on offers it too
     pages: for a kind of entity, the page of the app that shows it */
self.APP_DEVICE_KINDS = {
  "kinds": [
    {"domain": "onvif", "group": "מצלמות", "name": "מצלמה (כל מותג עם ONVIF)", "needs": "שם משתמש וסיסמה של המצלמה, ו-ONVIF מופעל בהגדרות שלה"},
    {"domain": "generic", "group": "מצלמות", "name": "מצלמה לפי כתובת וידאו (RTSP)", "needs": "כתובת ה-RTSP של המצלמה, שם משתמש וסיסמה"},
    {"domain": "reolink", "group": "מצלמות", "name": "מצלמות Reolink", "needs": "שם משתמש וסיסמה של המצלמות", "propose": {"username": "admin"}, "installer": true},
    {"domain": "webostv", "group": "טלוויזיה ורמקולים", "name": "טלוויזיית LG", "needs": "טלוויזיה דלוקה, ולאשר בה את הבקשה", "installer": true},
    {"domain": "samsungtv", "group": "טלוויזיה ורמקולים", "name": "טלוויזיית Samsung", "needs": "טלוויזיה דלוקה, ולאשר בה את הבקשה", "installer": true},
    {"domain": "androidtv_remote", "group": "טלוויזיה ורמקולים", "name": "טלוויזיה או סטרימר Android TV", "needs": "טלוויזיה דלוקה, והקוד שמופיע בה", "installer": true},
    {"domain": "cast", "group": "טלוויזיה ורמקולים", "name": "רמקולים ומסכים של Google (Chromecast)"},
    {"domain": "sonos", "group": "טלוויזיה ורמקולים", "name": "רמקולים של Sonos"},
    {"domain": "shelly", "group": "מתגים ושקעים", "name": "מתגים ושקעים של Shelly"},
    {"domain": "switcher_kis", "group": "מתגים ושקעים", "name": "Switcher (דוד ושקעים)"},
    {"domain": "tuya", "group": "מתגים ושקעים", "name": "מכשירי Tuya או Smart Life", "needs": "האפליקציה של היצרן בטלפון, לסריקת קוד"},
    {"domain": "tuya_local", "group": "מתגים ושקעים", "name": "מכשיר Tuya בחיבור מקומי", "needs": "מזהה המכשיר והמפתח המקומי שלו"},
    {"domain": "broadlink", "group": "שלטים ורכזות", "name": "שלט אינפרה-אדום Broadlink"},
    {"domain": "zha", "group": "שלטים ורכזות", "name": "רכזת Zigbee", "needs": "מתאם Zigbee מחובר לקופסה"},
    {"domain": "matter", "group": "שלטים ורכזות", "name": "מכשיר Matter"},
    {"domain": "roborock", "group": "שואבים רובוטיים", "name": "שואב רובוטי Roborock", "needs": "הדוא\"ל של החשבון וקוד שנשלח אליו"},
    {"domain": "dreame_vacuum", "group": "שואבים רובוטיים", "name": "שואב רובוטי Dreame", "needs": "שם משתמש וסיסמה של Dreamehome", "propose": {"country": "sg"}, "installer": true},
    {"domain": "tadiran", "group": "מזגנים", "name": "מזגני תדיראן", "needs": "הטלפון שרשום באפליקציה (עם +972) וקוד שיגיע ב-SMS", "installer": true},
    {"domain": "tuya_smart_ir_ac", "group": "מזגנים", "name": "מזגנים בשלט Tuya", "needs": "Access ID ו-Access Secret מפרויקט ב-iot.tuya.com", "propose": {"country": "eu"}, "installer": true}
  ],
  "pages": {"camera": "cameras", "light": "lights", "switch": "devices", "climate": "climate", "media_player": "media", "remote": "tv-remote", "vacuum": "vacuum", "cover": "covers"}
};
