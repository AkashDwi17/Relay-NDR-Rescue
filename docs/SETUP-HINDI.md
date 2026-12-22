# Relay v4 · Windows और deployment

## 1. नया folder खोलें

ZIP को D:\Relay-v4 में extract करें। पुराने project को सुरक्षित रखें। इस folder में official.py और requirements.txt सीधे दिखने चाहिए। अपने पहले से चल रहे Python environment का उपयोग कर सकते हैं।

~~~powershell
Set-Location D:\Relay-v4
$py = 'D:\Relay-NDR-v2\.venv\Scripts\python.exe'
if (!(Test-Path $py)) { python -m venv .venv; $py = '.\.venv\Scripts\python.exe' }
& $py -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
& $py pilot.py fetch
& $py run.py check
~~~

नए folder में तीन अलग email और 15 या अधिक अक्षर वाले अलग passwords के साथ accounts बनाएं। Terminal में password लिखते समय वह दिखाई नहीं देगा।

~~~powershell
& $py desk_auth.py create admin
& $py desk_auth.py create operations
& $py desk_auth.py create judge
& $py official.py
~~~

http://127.0.0.1:8000 खोलें। Port busy होने पर .env में RELAY_PORT=8010 करें और server फिर शुरू करें। नए terminal में उसी folder से दूसरे test tenant पर एक वास्तविक sandbox booking जांचें।

~~~powershell
Set-Location D:\Relay-v4
& 'D:\Relay-NDR-v2\.venv\Scripts\python.exe' official.py verify
~~~

अगर नया environment बनाया था तो .\.venv\Scripts\python.exe official.py verify चलाएं। पहली बार official.py खुद sandbox.key बनाता है। पुरानी .env या private files public repo में न डालें। Existing v3 में बदलाव चाहिए तो पुराने source edits का backup लेकर, पुरानी project root से उसके Python से D:\Relay-v4\install.py चलाएं। इससे source files बदलेंगी। पुरानी .env में नए voice fields खुद जोड़ने होंगे। अलग reviewed fork पर installer चलाने से पहले अपने changes compare करें।

## 2. कौन सी credentials चाहिए

| Setting | क्या भरना है |
|---|---|
| TMS_API_KEY | Local में खाली छोड़ें। Hosting में private sandbox.key की value secret में रखें। नई deployment के लिए अलग tenant बेहतर है। |
| DATA_KEY | Local में खाली रखने पर desk.key बनती है। Hosting में README के command से नई Fernet key एक बार बनाएं। Existing DB के लिए उसकी original key चाहिए। |
| OPS_TOKEN | अब आवश्यक नहीं है। Login account और password से होगा। |
| GEMINI_API_KEY, GEMINI_MODEL | वैकल्पिक। Google AI Studio से नई key और उस account में उपलब्ध text model का exact ID दें। पुरानी साझा key revoke करें। इनके बिना local classifier चलेगा। |
| PILOT_COST_INR | सभी pilot खर्चों का कुल numeric amount दें। उदाहरण 350। अनुमानित खर्च को वास्तविक न बताएं। |
| REMINDER_SECONDS | Default 1800। समय पूरा होने पर एक reminder और अगले interval के बाद human handoff। Demo में 30 या 60 रख सकते हैं। |
| ENABLE_EVAL | Hosted evaluation में true। Local official.py इसे खुद enable करता है। |
| VOICE_MODE | off, simulate, test या customer। पहली बार off रखें। |

## 3. Voice का परीक्षण

Judge में No reply · voice चुनें। Play preview से browser की उपलब्ध आवाज़ में हिंदी सुनें। यह simulated है और Twilio की जरूरत नहीं है। अगर आवाज़ न आए तो OS में Hindi speech voice check करें। Admin में counts और Operations की Activity में call status देखें।

बिना कोई call किए पूरा timer test करने के लिए नए sandbox में VOICE_MODE=simulate और REMINDER_SECONDS=30 पहले से सेट करें। किसी नए shipment पर जवाब न दें। एक reminder के बाद Human और Voice · Simulated दिखेगा। Scheduler हर पांच सेकंड में चलता है। पहले से Human हो चुके cases दोबारा trigger नहीं होंगे।

### अपने नंबर पर एक वास्तविक test call

1. [Twilio Console](https://console.twilio.com/) से Account SID, Auth Token और Voice-enabled caller number लें। Trial में destination verification, balance और India geographic permissions check करें। भारत के लिए [Twilio guidelines](https://www.twilio.com/en-us/guidelines/in/voice) देखें। Charges लग सकते हैं।
2. Official dashboard में नया Waiting shipment चुनें जिसका language HI या Hinglish हो। उसके लिए अपना AWB copy करें। Server रोकें। किसी वास्तविक ग्राहक या dataset से मिले नंबर पर test न करें।
3. नीचे के fields .env में भरें। दोनों phone numbers में + और country code लगाएं। From आपका provider caller ID और To आपका अपना consented test phone है। Placeholder values बदलें।

~~~dotenv
VOICE_MODE=test
VOICE_CONSENT=true
VOICE_AWB=YOUR_SELECTED_AWB
VOICE_TO=<your-E164-test-number>
TWILIO_ACCOUNT_SID=<your-account-sid>
TWILIO_AUTH_TOKEN=<your-auth-token>
TWILIO_FROM=<your-Twilio-number>
REMINDER_SECONDS=60
~~~

4. official.py फिर चलाएं और चुने हुए shipment पर कोई जवाब न दें। एक reminder के बाद दूसरे interval पर desk handoff और एक call request होगी। केवल चुना हुआ AWB eligible है। Test mode में नंबर VOICE_TO से ही आता है। Provider accepted का अर्थ request स्वीकार होना है। Call उठी या नहीं, Twilio Call Logs में जांचें। Unverified पर पहले provider logs देखें। Automatic retry बंद है।
5. Test के बाद VOICE_MODE=off, VOICE_CONSENT=false और REMINDER_SECONDS=1800 करके restart करें। Short interval पूरे desk पर लागू है। Evaluation के दौरान test mode बंद रखें।

Customer mode में एक ही approved AWB और VOICE_TO को उसी customer के recorded phone से match करना होता है। यह consent का प्रमाण नहीं है। नंबर, अनुमति और समय operator को अलग से verify करने हैं। STOP या जवाब के बाद नया request नहीं भेजा जाता। Provider को पहले से दिया हुआ call वापस नहीं लिया जा सकता। यह एकतरफा सूचना है। स्लॉट चुनने के लिए ग्राहक chat में जवाब देता है।

## 4. Hosting

README में GitHub और Docker deployment के चरण हैं। Persistent /data volume और HTTPS ज़रूरी हैं। Hosting में .env.example के mock values सीधे न डालें। Host पर admin, operations और judge accounts फिर बनाएं। Login credentials केवल private submission field में दें। Incognito में dashboard खोलकर sign-in, Judge simulation और logout जांचें। Live URL पर official.py verify चलाने के बाद ही submission करें।
