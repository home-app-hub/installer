/* The kinds of devices offered first when one is added, in the words of a person. The one list: the "add device" page (add-device.html) reads it, and so does the installer's
   screen (installer/connect.py, which gets a copy of this file when the add-on is published). The object is pure JSON.
     name: what it is called   needs: what the person has to have at hand   propose: values put in the form ahead   installer: the installer add-on offers it too
     pages: for a kind of entity, the page of the app that shows it */
self.APP_DEVICE_KINDS = {
  "kinds": [
    {"domain": "onvif", "name": "מצלמה (כל מותג עם ONVIF)", "needs": "שם משתמש וסיסמה של המצלמה, ו-ONVIF מופעל בהגדרות שלה"},
    {"domain": "generic", "name": "מצלמה לפי כתובת וידאו (RTSP)", "needs": "כתובת ה-RTSP של המצלמה, שם משתמש וסיסמה"},
    {"domain": "reolink", "name": "מצלמות Reolink", "needs": "שם משתמש וסיסמה של המצלמות", "propose": {"username": "admin"}, "installer": true},
    {"domain": "webostv", "name": "טלוויזיית LG", "needs": "טלוויזיה דלוקה, ולאשר בה את הבקשה", "installer": true},
    {"domain": "samsungtv", "name": "טלוויזיית Samsung", "needs": "טלוויזיה דלוקה, ולאשר בה את הבקשה", "installer": true},
    {"domain": "androidtv_remote", "name": "טלוויזיה או סטרימר Android TV", "needs": "טלוויזיה דלוקה, והקוד שמופיע בה", "installer": true},
    {"domain": "cast", "name": "רמקולים ומסכים של Google (Chromecast)"},
    {"domain": "sonos", "name": "רמקולים של Sonos"},
    {"domain": "shelly", "name": "מתגים ושקעים של Shelly"},
    {"domain": "switcher_kis", "name": "Switcher (דוד ושקעים)"},
    {"domain": "tuya", "name": "מכשירי Tuya או Smart Life", "needs": "האפליקציה של היצרן בטלפון, לסריקת קוד"},
    {"domain": "tuya_local", "name": "מכשיר Tuya בחיבור מקומי", "needs": "מזהה המכשיר והמפתח המקומי שלו"},
    {"domain": "broadlink", "name": "שלט אינפרה-אדום Broadlink"},
    {"domain": "zha", "name": "רכזת Zigbee", "needs": "מתאם Zigbee מחובר לקופסה"},
    {"domain": "matter", "name": "מכשיר Matter"},
    {"domain": "roborock", "name": "שואב רובוטי Roborock", "needs": "הדוא\"ל של החשבון וקוד שנשלח אליו"},
    {"domain": "dreame_vacuum", "name": "שואב רובוטי Dreame", "needs": "שם משתמש וסיסמה של Dreamehome", "propose": {"country": "sg"}, "installer": true},
    {"domain": "tadiran", "name": "מזגני תדיראן", "needs": "הטלפון שרשום באפליקציה (עם +972) וקוד שיגיע ב-SMS", "installer": true},
    {"domain": "tuya_smart_ir_ac", "name": "מזגנים בשלט Tuya", "needs": "Access ID ו-Access Secret מפרויקט ב-iot.tuya.com", "propose": {"country": "eu"}, "installer": true}
  ],
  "pages": {"camera": "cameras", "light": "lights", "switch": "devices", "climate": "climate", "media_player": "media", "remote": "tv-remote", "vacuum": "vacuum", "cover": "covers"}
};
