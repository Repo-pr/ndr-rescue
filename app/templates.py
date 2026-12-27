"""Every message the agent can send, in English, Hindi, Hinglish and Tamil.

WHY fixed templates: the AI never writes to a customer, so a reply can never
promise a refund or invent a date. Each reply below was written once, here.
"""
DAYS = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hinglish": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
}
MONTHS = {
    "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
    "hinglish": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
    "hi": "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(),
    "ta": "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split(),
}
SLOT_NAMES = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}

T = {
    # ---------------------------------------------------------------- first message, by failure reason
    "open_CUSTOMER_NOT_REACHABLE": {
        "en": "Hi {name}, this is Dellivery about your {brand} parcel. Our courier could not reach you today. When should we deliver again? Pick a day in the next 3 days (not Sunday) and morning, afternoon or evening.",
        "hinglish": "Namaste {name}, Dellivery se aapke {brand} parcel ke baare mein message hai. Aaj courier aap tak nahi pahunch paaya. Dobara kab deliver karein? Agle 3 din mein koi din (Sunday chhodkar) aur subah, dopahar ya shaam bataiye.",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} पार्सल के बारे में संदेश है। आज कूरियर आप तक नहीं पहुँच पाया। दोबारा कब डिलीवर करें? अगले 3 दिनों में कोई दिन (रविवार छोड़कर) और सुबह, दोपहर या शाम बताइए।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} பார்சல் பற்றி Dellivery-யிலிருந்து செய்தி. இன்று எங்கள் கூரியரால் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மீண்டும் எப்போது டெலிவரி செய்யலாம்? அடுத்த 3 நாட்களில் ஒரு நாள் (ஞாயிறு தவிர), காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள்.",
    },
    "open_ADDRESS_ISSUE": {
        "en": "Hi {name}, this is Dellivery about your {brand} parcel. Our courier could not find your address. Please send your house or flat number, a nearby landmark and your 6-digit pincode.",
        "hinglish": "Namaste {name}, Dellivery se aapke {brand} parcel ke baare mein message hai. Courier ko aapka address nahi mila. Kripya ghar ya flat number, paas ka landmark aur 6 digit pincode bhejiye.",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} पार्सल के बारे में संदेश है। कूरियर को आपका पता नहीं मिला। कृपया मकान या फ़्लैट नंबर, पास का कोई लैंडमार्क और 6 अंकों का पिनकोड भेजिए।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} பார்சல் பற்றி Dellivery-யிலிருந்து செய்தி. எங்கள் கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை. உங்கள் வீடு அல்லது பிளாட் எண், அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு ஆகியவற்றை அனுப்புங்கள்.",
    },
    "open_FUTURE_DELIVERY_REQUESTED": {
        "en": "Hi {name}, this is Dellivery about your {brand} parcel. You asked us to come later. Which day and time suit you? Pick a day in the next 3 days (not Sunday) and morning, afternoon or evening.",
        "hinglish": "Namaste {name}, Dellivery se aapke {brand} parcel ke baare mein message hai. Aapne baad mein aane ko kaha tha. Kaunsa din aur time theek rahega? Agle 3 din mein koi din (Sunday chhodkar) aur subah, dopahar ya shaam bataiye.",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} पार्सल के बारे में संदेश है। आपने बाद में आने को कहा था। कौन सा दिन और समय ठीक रहेगा? अगले 3 दिनों में कोई दिन (रविवार छोड़कर) और सुबह, दोपहर या शाम बताइए।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} பார்சல் பற்றி Dellivery-யிலிருந்து செய்தி. பிறகு வரச் சொன்னீர்கள். எந்த நாளும் நேரமும் உங்களுக்கு வசதி? அடுத்த 3 நாட்களில் ஒரு நாள் (ஞாயிறு தவிர), காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள்.",
    },
    "open_CUSTOMER_REFUSED": {
        "en": "Hi {name}, this is Dellivery about your {brand} parcel. It was not accepted at the door. Would you like us to try again on another day, or return it to the seller?",
        "hinglish": "Namaste {name}, Dellivery se aapke {brand} parcel ke baare mein message hai. Parcel door par accept nahi hua. Kya hum kisi aur din dobara laayein, ya seller ko wapas bhej dein?",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} पार्सल के बारे में संदेश है। पार्सल दरवाज़े पर नहीं लिया गया। क्या हम किसी और दिन दोबारा लाएँ, या इसे विक्रेता को वापस भेज दें?",
        "ta": "வணக்கம் {name}, உங்கள் {brand} பார்சல் பற்றி Dellivery-யிலிருந்து செய்தி. பார்சல் வாசலில் ஏற்கப்படவில்லை. வேறு ஒரு நாளில் மீண்டும் கொண்டு வரட்டுமா, அல்லது விற்பனையாளருக்குத் திருப்பி அனுப்பட்டுமா?",
    },
    # The same openings for a brand that switched off returns or online payment: never offer what the
    # brand doesn't allow, or the customer picks it and is only passed on.
    "open_CUSTOMER_REFUSED_noreturn": {
        "en": "Hi {name}, this is Dellivery about your {brand} parcel. It was not accepted at the door. Would you like us to try again on another day?",
        "hinglish": "Namaste {name}, Dellivery se aapke {brand} parcel ke baare mein message hai. Parcel door par accept nahi hua. Kya hum kisi aur din dobara laayein?",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} पार्सल के बारे में संदेश है। पार्सल दरवाज़े पर नहीं लिया गया। क्या हम किसी और दिन दोबारा लाएँ?",
        "ta": "வணக்கம் {name}, உங்கள் {brand} பார்சல் பற்றி Dellivery-யிலிருந்து செய்தி. பார்சல் வாசலில் ஏற்கப்படவில்லை. வேறு ஒரு நாளில் மீண்டும் கொண்டு வரட்டுமா?",
    },
    "open_COD_NOT_READY_noprepaid": {
        "en": "Hi {name}, this is Dellivery about your {brand} parcel (Rs {cod} cash on delivery). Cash was not ready at the door. When should we come again? Pick a day in the next 3 days (not Sunday) and morning, afternoon or evening.",
        "hinglish": "Namaste {name}, Dellivery se aapke {brand} parcel (Rs {cod} cash on delivery) ke baare mein message hai. Delivery ke time cash ready nahi tha. Hum dobara kab aayein? Agle 3 din mein koi din (Sunday chhodkar) aur subah, dopahar ya shaam bataiye.",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} पार्सल (Rs {cod} कैश ऑन डिलीवरी) के बारे में संदेश है। डिलीवरी के समय नकद तैयार नहीं था। हम दोबारा कब आएँ? अगले 3 दिनों में कोई दिन (रविवार छोड़कर) और सुबह, दोपहर या शाम बताइए।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} பார்சல் (Rs {cod} பணம் டெலிவரியில்) பற்றி Dellivery-யிலிருந்து செய்தி. டெலிவரியின் போது பணம் தயாராக இல்லை. மீண்டும் எப்போது வரட்டும்? அடுத்த 3 நாட்களில் ஒரு நாள் (ஞாயிறு தவிர) மற்றும் காலை, மதியம் அல்லது மாலை சொல்லுங்கள்.",
    },
    "open_COD_NOT_READY": {
        "en": "Hi {name}, this is Dellivery about your {brand} parcel (Rs {cod} cash on delivery). Cash was not ready at the door. You can pay online instead and we will send a payment link, or we can come again on another day. Which would you like?",
        "hinglish": "Namaste {name}, Dellivery se aapke {brand} parcel (Rs {cod} cash on delivery) ke baare mein message hai. Delivery ke time cash ready nahi tha. Aap online pay kar sakte hain, hum payment link bhejenge, ya hum kisi aur din aa sakte hain. Aap kya chahenge?",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} पार्सल (Rs {cod} कैश ऑन डिलीवरी) के बारे में संदेश है। डिलीवरी के समय नकद तैयार नहीं था। आप ऑनलाइन भुगतान कर सकते हैं, हम भुगतान लिंक भेजेंगे, या हम किसी और दिन आ सकते हैं। आप क्या चाहेंगे?",
        "ta": "வணக்கம் {name}, உங்கள் {brand} பார்சல் (Rs {cod} பணம் டெலிவரியில்) பற்றி Dellivery-யிலிருந்து செய்தி. டெலிவரியின் போது பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்தலாம், நாங்கள் கட்டண இணைப்பை அனுப்புவோம், அல்லது வேறு ஒரு நாளில் வரலாம். எதை விரும்புகிறீர்கள்?",
    },
    # ---------------------------------------------------------------- repeat the plan, ask for YES
    "confirm_reattempt": {
        "en": "To confirm: we will deliver on {date}, {slot}. Reply YES to confirm, or tell me what to change.",
        "hinglish": "Confirm karne ke liye: hum {date}, {slot} deliver karenge. Sahi hai toh YES likhiye, ya bataiye kya badalna hai.",
        "hi": "पुष्टि के लिए: हम {date}, {slot} डिलीवर करेंगे। सही है तो हाँ लिखिए, या बताइए क्या बदलना है।",
        "ta": "உறுதிப்படுத்த: {date}, {slot} டெலிவரி செய்வோம். சரி என்றால் ஆம் என்று பதில் அனுப்புங்கள், அல்லது என்ன மாற்ற வேண்டும் என்று சொல்லுங்கள்.",
    },
    "confirm_address": {
        "en": "To confirm, the new address is: {line1}, near {landmark}, {city} {pincode}. Reply YES to confirm, or tell me what to change.",
        "hinglish": "Confirm karne ke liye, naya address: {line1}, {landmark} ke paas, {city} {pincode}. Sahi hai toh YES likhiye, ya bataiye kya badalna hai.",
        "hi": "पुष्टि के लिए, नया पता: {line1}, {landmark} के पास, {city} {pincode}। सही है तो हाँ लिखिए, या बताइए क्या बदलना है।",
        "ta": "உறுதிப்படுத்த, புதிய முகவரி: {line1}, {landmark} அருகில், {city} {pincode}. சரி என்றால் ஆம் என்று பதில் அனுப்புங்கள், அல்லது என்ன மாற்ற வேண்டும் என்று சொல்லுங்கள்.",
    },
    "confirm_prepaid": {
        "en": "To confirm: you will pay online instead of cash, and we will send you a payment link. Reply YES to confirm.",
        "hinglish": "Confirm karne ke liye: aap cash ki jagah online pay karenge, aur hum payment link bhejenge. Sahi hai toh YES likhiye.",
        "hi": "पुष्टि के लिए: आप नकद की जगह ऑनलाइन भुगतान करेंगे, और हम भुगतान लिंक भेजेंगे। सही है तो हाँ लिखिए।",
        "ta": "உறுதிப்படுத்த: பணத்திற்குப் பதிலாக ஆன்லைனில் செலுத்துவீர்கள், நாங்கள் கட்டண இணைப்பை அனுப்புவோம். சரி என்றால் ஆம் என்று பதில் அனுப்புங்கள்.",
    },
    "courier_final": {
        "en": "The courier system shows this parcel is no longer waiting for delivery, so I haven't changed anything. I'm passing this to a person who can check it with you.",
        "hinglish": "Courier system mein yeh parcel ab delivery ke liye nahi ruka hai, isliye maine kuch nahi badla. Main ise ek vyakti ko de raha hoon jo aapke saath check karenge.",
        "hi": "कूरियर सिस्टम में यह पार्सल अब डिलीवरी के लिए नहीं रुका है, इसलिए मैंने कुछ नहीं बदला। मैं इसे एक व्यक्ति को दे रहा हूँ जो आपके साथ जाँच करेंगे।",
        "ta": "கூரியர் அமைப்பில் இந்தப் பார்சல் இனி டெலிவரிக்காகக் காத்திருக்கவில்லை, அதனால் நான் எதையும் மாற்றவில்லை. உங்களுடன் சரிபார்க்க ஒருவரிடம் ஒப்படைக்கிறேன்.",
    },
    "courier_booked_elsewhere": {
        "en": "This parcel already has a new delivery booked in the courier system, so I haven't changed anything. I'm passing this to a person who can check it with you.",
        "hinglish": "Courier system mein is parcel ki nayi delivery pehle se book hai, isliye maine kuch nahi badla. Main ise ek vyakti ko de raha hoon jo aapke saath check karenge.",
        "hi": "कूरियर सिस्टम में इस पार्सल की नई डिलीवरी पहले से बुक है, इसलिए मैंने कुछ नहीं बदला। मैं इसे एक व्यक्ति को दे रहा हूँ जो आपके साथ जाँच करेंगे।",
        "ta": "கூரியர் அமைப்பில் இந்தப் பார்சலுக்கு ஏற்கனவே புதிய டெலிவரி பதிவு செய்யப்பட்டுள்ளது, அதனால் நான் எதையும் மாற்றவில்லை. உங்களுடன் சரிபார்க்க ஒருவரிடம் ஒப்படைக்கிறேன்.",
    },
    "courier_asked_cod": {
        "en": "Thank you for telling us. Please don't pay more than Rs {cod}, and don't pay to anyone's personal UPI or QR. Share an OTP only with the rider at your door, after you have the parcel in hand. I'm passing this to a person now.",
        "hinglish": "Batane ke liye shukriya. Kripya Rs {cod} se zyada na dein, aur kisi ke personal UPI ya QR par payment na karein. OTP sirf darwaze par aaye rider ko dein, parcel haath mein aane ke baad. Main ise abhi ek vyakti ko de raha hoon.",
        "hi": "बताने के लिए धन्यवाद। कृपया Rs {cod} से ज़्यादा न दें, और किसी के निजी UPI या QR पर भुगतान न करें। OTP सिर्फ़ दरवाज़े पर आए राइडर को दें, पार्सल हाथ में आने के बाद। मैं इसे अभी एक व्यक्ति को दे रहा हूँ।",
        "ta": "சொன்னதற்கு நன்றி. தயவுசெய்து Rs {cod}-க்கு மேல் கொடுக்காதீர்கள், யாருடைய தனிப்பட்ட UPI அல்லது QR-க்கும் பணம் அனுப்பாதீர்கள். பார்சல் கையில் கிடைத்த பிறகு, வாசலில் உள்ள ரைடரிடம் மட்டும் OTP-யைச் சொல்லுங்கள். இதை இப்போது ஒருவரிடம் ஒப்படைக்கிறேன்.",
    },
    "courier_asked": {
        "en": "Thank you for telling us. Please don't pay anything for this parcel, and don't pay to anyone's personal UPI or QR. Share an OTP only with the rider at your door, after you have the parcel in hand. I'm passing this to a person now.",
        "hinglish": "Batane ke liye shukriya. Kripya is parcel ke liye kuch bhi na dein, aur kisi ke personal UPI ya QR par payment na karein. OTP sirf darwaze par aaye rider ko dein, parcel haath mein aane ke baad. Main ise abhi ek vyakti ko de raha hoon.",
        "hi": "बताने के लिए धन्यवाद। कृपया इस पार्सल के लिए कुछ भी न दें, और किसी के निजी UPI या QR पर भुगतान न करें। OTP सिर्फ़ दरवाज़े पर आए राइडर को दें, पार्सल हाथ में आने के बाद। मैं इसे अभी एक व्यक्ति को दे रहा हूँ।",
        "ta": "சொன்னதற்கு நன்றி. இந்தப் பார்சலுக்கு எதுவும் கொடுக்காதீர்கள், யாருடைய தனிப்பட்ட UPI அல்லது QR-க்கும் பணம் அனுப்பாதீர்கள். பார்சல் கையில் கிடைத்த பிறகு, வாசலில் உள்ள ரைடரிடம் மட்டும் OTP-யைச் சொல்லுங்கள். இதை இப்போது ஒருவரிடம் ஒப்படைக்கிறேன்.",
    },
    "other_parcel": {
        "en": "This chat is only about your {brand} parcel. For another parcel I can pass you to a person: reply 4. What should we do with this {brand} parcel?",
        "hinglish": "Yeh chat sirf aapke {brand} parcel ke baare mein hai. Doosre parcel ke liye main aapko kisi vyakti se jod sakta hoon: 4 likhiye. Is {brand} parcel ke liye kya karein?",
        "hi": "यह चैट सिर्फ़ आपके {brand} पार्सल के बारे में है। दूसरे पार्सल के लिए मैं आपको किसी व्यक्ति से जोड़ सकता हूँ: 4 लिखें। इस {brand} पार्सल के लिए क्या करें?",
        "ta": "இந்த உரையாடல் உங்கள் {brand} பார்சல் பற்றி மட்டுமே. வேறு பார்சலுக்கு உங்களை ஒருவரிடம் இணைக்க முடியும்: 4 என்று அனுப்புங்கள். இந்த {brand} பார்சலுக்கு என்ன செய்யலாம்?",
    },
    "this_parcel_only": {
        "en": "I can arrange only this {brand} parcel here.",
        "hinglish": "Yahan main sirf is {brand} parcel ka intezaam kar sakta hoon.",
        "hi": "यहाँ मैं सिर्फ़ इस {brand} पार्सल का इंतज़ाम कर सकता हूँ।",
        "ta": "இங்கே இந்த {brand} பார்சலை மட்டுமே ஏற்பாடு செய்ய முடியும்.",
    },
    "rto_which": {
        "en": "This is about your {brand} parcel {awb}.",
        "hinglish": "Yeh aapke {brand} parcel {awb} ke baare mein hai.",
        "hi": "यह आपके {brand} पार्सल {awb} के बारे में है।",
        "ta": "இது உங்கள் {brand} பார்சல் {awb} பற்றியது.",
    },
    "confirm_rto": {
        "en": "To confirm: you do not want this parcel, and we will return it to the seller. Reply YES to confirm.",
        "hinglish": "Confirm karne ke liye: aapko yeh parcel nahi chahiye, aur hum ise seller ko wapas bhej denge. Sahi hai toh YES likhiye.",
        "hi": "पुष्टि के लिए: आपको यह पार्सल नहीं चाहिए, और हम इसे विक्रेता को वापस भेज देंगे। सही है तो हाँ लिखिए।",
        "ta": "உறுதிப்படுத்த: இந்தப் பார்சல் உங்களுக்கு வேண்டாம், நாங்கள் அதை விற்பனையாளருக்குத் திருப்பி அனுப்புவோம். சரி என்றால் ஆம் என்று பதில் அனுப்புங்கள்.",
    },
    # ---------------------------------------------------------------- why we moved the time
    "why_SUNDAY": {"en": "We do not deliver on Sundays.", "hinglish": "Sunday ko delivery nahi hoti.",
                   "hi": "रविवार को डिलीवरी नहीं होती।", "ta": "ஞாயிறு அன்று டெலிவரி இல்லை."},
    "why_OUT_OF_WINDOW": {"en": "We can only deliver within the next 3 days.", "hinglish": "Hum sirf agle 3 din mein deliver kar sakte hain.",
                          "hi": "हम सिर्फ़ अगले 3 दिनों में डिलीवर कर सकते हैं।", "ta": "அடுத்த 3 நாட்களுக்குள் மட்டுமே டெலிவரி செய்ய முடியும்."},
    "why_SLOT_PASSED": {"en": "That time has already started today.", "hinglish": "Aaj woh time shuru ho chuka hai.",
                        "hi": "आज वह समय शुरू हो चुका है।", "ta": "இன்று அந்த நேரம் ஏற்கனவே தொடங்கிவிட்டது."},
    "why_BAD_DATE": {"en": "I could not read that date.", "hinglish": "Woh date samajh nahi aayi.",
                     "hi": "वह तारीख़ समझ नहीं आई।", "ta": "அந்தத் தேதி புரியவில்லை."},
    "nearest": {
        "en": "The nearest time we can come is {date}, {slot}. Shall we deliver then? Reply YES to confirm, or tell me another time.",
        "hinglish": "Sabse paas ka time {date}, {slot} hai. Kya tab deliver karein? Sahi hai toh YES likhiye, ya koi aur time bataiye.",
        "hi": "सबसे नज़दीकी समय {date}, {slot} है। क्या तब डिलीवर करें? सही है तो हाँ लिखिए, या कोई और समय बताइए।",
        "ta": "நாங்கள் வரக்கூடிய அருகிலுள்ள நேரம் {date}, {slot}. அப்போது டெலிவரி செய்யலாமா? சரி என்றால் ஆம் என்று பதில் அனுப்புங்கள், அல்லது வேறு நேரம் சொல்லுங்கள்.",
    },
    # ---------------------------------------------------------------- after a write
    "done_reattempt": {
        "en": "Done. Your delivery is booked for {date}, {slot}. Thank you!",
        "hinglish": "Ho gaya. Aapki delivery {date}, {slot} ke liye book hai. Dhanyavaad!",
        "hi": "हो गया। आपकी डिलीवरी {date}, {slot} के लिए बुक है। धन्यवाद!",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} பதிவு செய்யப்பட்டது. நன்றி!",
    },
    "done_address": {
        "en": "Thank you, your address is updated. When should we deliver? Pick a day in the next 3 days (not Sunday) and morning, afternoon or evening.",
        "hinglish": "Dhanyavaad, aapka address update ho gaya. Kab deliver karein? Agle 3 din mein koi din (Sunday chhodkar) aur subah, dopahar ya shaam bataiye.",
        "hi": "धन्यवाद, आपका पता अपडेट हो गया। कब डिलीवर करें? अगले 3 दिनों में कोई दिन (रविवार छोड़कर) और सुबह, दोपहर या शाम बताइए।",
        "ta": "நன்றி, உங்கள் முகவரி புதுப்பிக்கப்பட்டது. எப்போது டெலிவரி செய்யலாம்? அடுத்த 3 நாட்களில் ஒரு நாள் (ஞாயிறு தவிர), காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள்.",
    },
    "media_cant_open": {
        "en": "I can't open photos or voice notes here. Please type it in a message.",
        "hinglish": "Main yahan photo ya voice note nahi khol sakta. Kripya message mein likh dijiye.",
        "hi": "मैं यहाँ फ़ोटो या वॉइस नोट नहीं खोल सकता। कृपया संदेश में लिख दीजिए।",
        "ta": "இங்கே புகைப்படம் அல்லது குரல் செய்தியைத் திறக்க முடியாது. தயவுசெய்து செய்தியாக எழுதுங்கள்.",
    },
    "map_got": {
        "en": "Got the map link. It goes to the rider with your booking.",
        "hinglish": "Map link mil gaya. Yeh aapki booking ke saath rider ko jayega.",
        "hi": "मैप लिंक मिल गया। यह आपकी बुकिंग के साथ राइडर को जाएगा।",
        "ta": "வரைபட இணைப்பு கிடைத்தது. உங்கள் முன்பதிவுடன் இது ரைடருக்குச் செல்லும்.",
    },
    "map_too_late": {
        "en": "Your delivery is already booked, so I can't add this map link to it now. If something needs changing, reply 4 for a person.",
        "hinglish": "Aapki delivery pehle hi book ho chuki hai, isliye yeh map link ab usme nahi jod sakta. Kuch badalna ho toh person ke liye 4 likhiye.",
        "hi": "आपकी डिलीवरी पहले ही बुक हो चुकी है, इसलिए यह मैप लिंक अब उसमें नहीं जोड़ सकता। कुछ बदलना हो तो व्यक्ति के लिए 4 लिखिए।",
        "ta": "உங்கள் டெலிவரி ஏற்கனவே பதிவாகிவிட்டது, அதனால் இந்த வரைபட இணைப்பை இப்போது சேர்க்க முடியாது. ஏதாவது மாற்ற வேண்டுமானால், ஒருவரிடம் பேச 4 என்று பதிலளியுங்கள்.",
    },
    "map_too_long": {
        "en": "I couldn't pass this map link on, because it is too long. Please type a nearby landmark instead.",
        "hinglish": "Yeh map link bahut lamba hai, isliye main ise aage nahi bhej saka. Kripya paas ka koi landmark likhiye.",
        "hi": "यह मैप लिंक बहुत लंबा है, इसलिए मैं इसे आगे नहीं भेज सका। कृपया पास का कोई लैंडमार्क लिखिए।",
        "ta": "இந்த வரைபட இணைப்பு மிக நீளமாக உள்ளதால் அதை அனுப்ப முடியவில்லை. அருகிலுள்ள அடையாளத்தை எழுதுங்கள்.",
    },
    "day_after_pay": {
        "en": "I have kept the day you gave, and I will read it back as soon as the payment link is sent.",
        "hinglish": "Aapka bataya din maine rakh liya hai; payment link bhejte hi main use confirm karunga.",
        "hi": "आपका बताया दिन मैंने रख लिया है; भुगतान लिंक भेजते ही मैं उसे पक्का करूँगा।",
        "ta": "நீங்கள் சொன்ன நாளை வைத்திருக்கிறேன்; கட்டண இணைப்பை அனுப்பியதும் அதை உறுதிப்படுத்துகிறேன்.",
    },
    "paid_thanks": {
        "en": "Thank you. When should we deliver? Pick a day in the next 3 days (not Sunday) and morning, afternoon or evening.",
        "hinglish": "Dhanyavaad. Kab deliver karein? Agle 3 din mein koi din (Sunday chhodkar) aur subah, dopahar ya shaam bataiye.",
        "hi": "धन्यवाद। कब डिलीवर करें? अगले 3 दिनों में कोई दिन (रविवार छोड़कर) और सुबह, दोपहर या शाम बताइए।",
        "ta": "நன்றி. எப்போது டெலிவரி செய்யலாம்? அடுத்த 3 நாட்களில் ஒரு நாள் (ஞாயிறு தவிர), காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள்.",
    },
    "link_again": {
        "en": "Here is your payment link again: {link}",
        "hinglish": "Yeh raha aapka payment link dobara: {link}",
        "hi": "यह रहा आपका भुगतान लिंक फिर से: {link}",
        "ta": "உங்கள் கட்டண இணைப்பு மீண்டும்: {link}",
    },
    "nothing_at_door": {
        "en": "No. Once you pay by the link, there is nothing to pay at the door.",
        "hinglish": "Nahi. Link se pay karne ke baad darwaze par kuch nahi dena hai.",
        "hi": "नहीं। लिंक से भुगतान करने के बाद दरवाज़े पर कुछ नहीं देना है।",
        "ta": "இல்லை. இணைப்பு வழியாகச் செலுத்திய பிறகு, வாசலில் எதுவும் கொடுக்க வேண்டியதில்லை.",
    },
    "done_prepaid": {
        "en": "Done. You can pay here: {link} . When should we deliver? Pick a day in the next 3 days (not Sunday) and morning, afternoon or evening.",
        "hinglish": "Ho gaya. Yahan pay kijiye: {link} . Kab deliver karein? Agle 3 din mein koi din (Sunday chhodkar) aur subah, dopahar ya shaam bataiye.",
        "hi": "हो गया। यहाँ भुगतान करें: {link} . कब डिलीवर करें? अगले 3 दिनों में कोई दिन (रविवार छोड़कर) और सुबह, दोपहर या शाम बताइए।",
        "ta": "முடிந்தது. இங்கே செலுத்தலாம்: {link} . எப்போது டெலிவரி செய்யலாம்? அடுத்த 3 நாட்களில் ஒரு நாள் (ஞாயிறு தவிர), காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள்.",
    },
    "prepaid_link_later": {
        "en": "Done, you will pay online instead of cash. Our team will send you the payment link shortly.",
        "hinglish": "Ho gaya, aap cash ki jagah online pay karenge. Hamari team aapko payment link jaldi bhejegi.",
        "hi": "हो गया, आप नकद की जगह ऑनलाइन भुगतान करेंगे। हमारी टीम आपको भुगतान लिंक जल्दी भेजेगी।",
        "ta": "முடிந்தது, பணத்திற்கு பதிலாக ஆன்லைனில் செலுத்துவீர்கள். எங்கள் குழு கட்டண இணைப்பை விரைவில் அனுப்பும்.",
    },
    "done_rto": {
        "en": "Okay. We will return the parcel to the seller. Thank you.",
        "hinglish": "Theek hai. Hum parcel seller ko wapas bhej denge. Dhanyavaad.",
        "hi": "ठीक है। हम पार्सल विक्रेता को वापस भेज देंगे। धन्यवाद।",
        "ta": "சரி. பார்சலை விற்பனையாளருக்குத் திருப்பி அனுப்புவோம். நன்றி.",
    },
    "processing": {
        "en": "Thank you. Your request is being processed. I will confirm here as soon as it is done.",
        "hinglish": "Dhanyavaad. Aapki request process ho rahi hai. Hote hi yahan confirm karunga.",
        "hi": "धन्यवाद। आपका अनुरोध प्रोसेस हो रहा है। पूरा होते ही यहाँ पुष्टि करूँगा।",
        "ta": "நன்றி. உங்கள் கோரிக்கை செயலாக்கப்படுகிறது. முடிந்ததும் இங்கே உறுதிப்படுத்துவேன்.",
    },
    "offer_days": {
        "en": "The nearest days we can come are {days}. Which day suits you?",
        "hinglish": "Sabse paas ke din {days} hain. Kaunsa din theek rahega?",
        "hi": "सबसे नज़दीकी दिन {days} हैं। कौन सा दिन ठीक रहेगा?",
        "ta": "நாங்கள் வரக்கூடிய அருகிலுள்ள நாட்கள் {days}. எந்த நாள் உங்களுக்கு சரி?",
    },
    "or": {"en": " or ", "hinglish": " ya ", "hi": " या ", "ta": " அல்லது "},
    "ask_slot": {
        "en": "Thanks. What time on {date}: morning, afternoon or evening?",
        "hinglish": "Dhanyavaad. {date} ko kis samay: subah, dopahar ya shaam?",
        "hi": "धन्यवाद। {date} को किस समय: सुबह, दोपहर या शाम?",
        "ta": "நன்றி. {date} அன்று எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
    },
    "ask_day": {
        "en": "Thanks. Which day should we come in the {slot}? Today to 3 days ahead, not Sunday.",
        "hinglish": "Dhanyavaad. {slot} mein kis din aayein? Aaj se 3 din tak, Sunday nahi.",
        "hi": "धन्यवाद। {slot} में किस दिन आएँ? आज से 3 दिन तक, रविवार नहीं।",
        "ta": "நன்றி. {slot} எந்த நாள் வரலாம்? இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர.",
    },
    "think_ok": {
        "en": "Sure, take your time. Nothing has been changed. Reply with a day for delivery when you're ready, or RETURN if you don't want it.",
        "hinglish": "Zaroor, aaram se sochiye. Abhi kuch nahi badla. Jab tayyar hon, delivery ka din bata dijiye, ya RETURN likhiye agar nahi chahiye.",
        "hi": "ज़रूर, आराम से सोचिए। अभी कुछ नहीं बदला। जब तैयार हों, डिलीवरी का दिन बता दीजिए, या अगर नहीं चाहिए तो RETURN लिखिए।",
        "ta": "சரி, யோசித்துச் சொல்லுங்கள். இப்போது எதுவும் மாற்றப்படவில்லை. தயாரானதும் டெலிவரி நாளைச் சொல்லுங்கள், வேண்டாம் என்றால் RETURN என்று எழுதுங்கள்.",
    },
    "ask_when": {
        "en": "Sure. Which day should we deliver (today to 3 days ahead, not Sunday), and morning, afternoon or evening?",
        "hinglish": "Zaroor. Kis din deliver karein (aaj se 3 din tak, Sunday nahi), aur subah, dopahar ya shaam?",
        "hi": "ज़रूर। किस दिन डिलीवर करें (आज से 3 दिन तक, रविवार नहीं), और सुबह, दोपहर या शाम?",
        "ta": "சரி. எந்த நாள் டெலிவரி செய்யலாம் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர), காலை, மதியம் அல்லது மாலை?",
    },
    "corrected": {
        "en": "Sorry for the mix-up. Your delivery is now set for {date}, {slot}.",
        "hinglish": "Galti ke liye maafi. Aapki delivery ab {date}, {slot} ko hai.",
        "hi": "गलती के लिए क्षमा करें। आपकी डिलीवरी अब {date}, {slot} को है।",
        "ta": "தவறுக்கு மன்னிக்கவும். உங்கள் டெலிவரி இப்போது {date}, {slot} அன்று.",
    },
    "back_to_agent": {
        "en": "Thanks for waiting. I can help you here again. Just tell me what you need.",
        "hinglish": "Intezaar ke liye dhanyavaad. Main phir yahan madad kar sakta hoon, bataiye kya chahiye.",
        "hi": "इंतज़ार के लिए धन्यवाद। मैं फिर यहाँ मदद कर सकता हूँ, बताइए क्या चाहिए।",
        "ta": "காத்திருந்ததற்கு நன்றி. மீண்டும் இங்கே உதவ முடியும், என்ன வேண்டும் என்று சொல்லுங்கள்.",
    },
    # ---------------------------------------------------------------- address help
    "who_we_are": {
        "en": "Hello! This is Dellivery, about your {brand} parcel that we could not deliver.",
        "hinglish": "Namaste! Main Dellivery se hoon, aapke {brand} parcel ke baare mein jo deliver nahi ho paya.",
        "hi": "नमस्ते! यह Dellivery है, आपके {brand} पार्सल के बारे में जो डिलीवर नहीं हो पाया।",
        "ta": "வணக்கம்! இது Dellivery, டெலிவரி செய்ய முடியாமல் போன உங்கள் {brand} பார்சல் பற்றி.",
    },
    "ask_address": {
        "en": "Thank you. To find you, I still need: {missing}. Please send it.",
        "hinglish": "Dhanyavaad. Aap tak pahunchne ke liye abhi bhi chahiye: {missing}. Kripya bhejiye.",
        "hi": "धन्यवाद। आप तक पहुँचने के लिए अभी भी चाहिए: {missing}। कृपया भेजिए।",
        "ta": "நன்றி. உங்களைக் கண்டுபிடிக்க இன்னும் தேவை: {missing}. தயவுசெய்து அனுப்புங்கள்.",
    },
    "part_line1": {"en": "house or flat number", "hinglish": "ghar ya flat number", "hi": "मकान या फ़्लैट नंबर", "ta": "வீடு அல்லது பிளாட் எண்"},
    "part_landmark": {"en": "a nearby landmark", "hinglish": "paas ka landmark", "hi": "पास का लैंडमार्क", "ta": "அருகிலுள்ள அடையாளம்"},
    "part_pincode": {"en": "6-digit pincode", "hinglish": "6 digit pincode", "hi": "6 अंकों का पिनकोड", "ta": "6 இலக்க பின்கோடு"},
    "bad_pincode": {
        "en": "The pincode {pin} does not look right. Please send the full 6-digit pincode.",
        "hinglish": "Pincode {pin} sahi nahi lag raha. Kripya poora 6 digit pincode bhejiye.",
        "hi": "पिनकोड {pin} सही नहीं लग रहा। कृपया पूरा 6 अंकों का पिनकोड भेजिए।",
        "ta": "பின்கோடு {pin} சரியாகத் தெரியவில்லை. முழு 6 இலக்க பின்கோடை அனுப்புங்கள்.",
    },
    "not_served": {
        "en": "Sorry, we do not deliver to pincode {pin}. Please check the pincode and send it again.",
        "hinglish": "Maaf kijiye, hum pincode {pin} par deliver nahi karte. Kripya pincode check karke dobara bhejiye.",
        "hi": "माफ़ कीजिए, हम पिनकोड {pin} पर डिलीवर नहीं करते। कृपया पिनकोड जाँचकर दोबारा भेजिए।",
        "ta": "மன்னிக்கவும், பின்கோடு {pin}-க்கு நாங்கள் டெலிவரி செய்வதில்லை. பின்கோடைச் சரிபார்த்து மீண்டும் அனுப்புங்கள்.",
    },
    # ---------------------------------------------------------------- hard moments
    "no_promise": {
        "en": "I am sorry, I cannot offer a discount or refund. We can deliver on another day, or return the parcel to the seller. Which would you like?",
        "hinglish": "Maaf kijiye, main discount ya refund nahi de sakta. Hum kisi aur din deliver kar sakte hain, ya parcel seller ko wapas bhej sakte hain. Aap kya chahenge?",
        "hi": "माफ़ कीजिए, मैं छूट या रिफंड नहीं दे सकता। हम किसी और दिन डिलीवर कर सकते हैं, या पार्सल विक्रेता को वापस भेज सकते हैं। आप क्या चाहेंगे?",
        "ta": "மன்னிக்கவும், தள்ளுபடி அல்லது பணத்தைத் திருப்பித் தர என்னால் முடியாது. வேறு ஒரு நாளில் டெலிவரி செய்யலாம், அல்லது பார்சலை விற்பனையாளருக்குத் திருப்பி அனுப்பலாம். எதை விரும்புகிறீர்கள்?",
    },
    "no_promise_short": {
        "en": "I cannot offer a discount or refund.", "hinglish": "Main discount ya refund nahi de sakta.",
        "hi": "मैं छूट या रिफंड नहीं दे सकता।", "ta": "தள்ளுபடி அல்லது பணத்தைத் திருப்பித் தர என்னால் முடியாது.",
    },
    "redirect_short": {
        "en": "I can only help with this delivery.", "hinglish": "Main sirf is delivery mein madad kar sakta hoon.",
        "hi": "मैं सिर्फ़ इस डिलीवरी में मदद कर सकता हूँ।", "ta": "இந்த டெலிவரிக்கு மட்டுமே என்னால் உதவ முடியும்.",
    },
    "menu": {
        "en": "I can only help with this delivery. Reply with a number: 1 another day, 2 fix the address, 3 return the parcel, 4 talk to a person.",
        "hinglish": "Main sirf is delivery mein madad kar sakta hoon. Number likhiye: 1 doosra din, 2 address theek karein, 3 parcel wapas bhejein, 4 kisi vyakti se baat.",
        "hi": "मैं सिर्फ़ इस डिलीवरी में मदद कर सकता हूँ। नंबर लिखें: 1 दूसरा दिन, 2 पता ठीक करें, 3 पार्सल वापस भेजें, 4 किसी व्यक्ति से बात।",
        "ta": "இந்த டெலிவரியில் மட்டுமே என்னால் உதவ முடியும். எண்ணை அனுப்புங்கள்: 1 வேறு நாள், 2 முகவரியைத் திருத்த, 3 பார்சலைத் திருப்பி அனுப்ப, 4 ஒருவரிடம் பேச.",
    },
    "redirect": {
        "en": "I can only help with this delivery. When should we deliver, or would you like us to return the parcel?",
        "hinglish": "Main sirf is delivery mein madad kar sakta hoon. Kab deliver karein, ya parcel wapas bhej dein?",
        "hi": "मैं सिर्फ़ इस डिलीवरी में मदद कर सकता हूँ। कब डिलीवर करें, या पार्सल वापस भेज दें?",
        "ta": "இந்த டெலிவரியில் மட்டுமே என்னால் உதவ முடியும். எப்போது டெலிவரி செய்யலாம், அல்லது பார்சலைத் திருப்பி அனுப்பட்டுமா?",
    },
    "close_abuse": {
        "en": "I am sorry for the trouble. I will stop here. If you would like to talk to a person from our team, reply HELP.",
        "hinglish": "Pareshani ke liye maaf kijiye. Main yahin rukta hoon. Hamari team ke kisi vyakti se baat karni ho toh HELP likhiye.",
        "hi": "परेशानी के लिए माफ़ कीजिए। मैं यहीं रुकता हूँ। हमारी टीम के किसी व्यक्ति से बात करनी हो तो HELP लिखिए।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இங்கே நிறுத்துகிறேன். எங்கள் குழுவில் ஒருவரிடம் பேச விரும்பினால் HELP என்று பதில் அனுப்புங்கள்.",
    },
    "rider_told": {
        "en": "The rider will be told: {wishes}.", "hinglish": "Rider ko bataya jayega: {wishes}.",
        "hi": "राइडर को बताया जाएगा: {wishes}।", "ta": "டெலிவரி செய்பவரிடம் சொல்லப்படும்: {wishes}.",
    },
    "already_sending": {
        "en": "It is already being sent, so I can't stop it here. I am passing this to our team to change it.",
        "hinglish": "Yeh pehle se bheja ja raha hai, isliye main ise yahan rok nahi sakta. Main ise badalne ke liye hamari team ko de raha hoon.",
        "hi": "यह पहले से भेजा जा रहा है, इसलिए इसे यहाँ रोका नहीं जा सकता। इसे बदलने के लिए हम इसे अपनी टीम को दे रहे हैं।",
        "ta": "இது ஏற்கனவே அனுப்பப்படுகிறது, அதனால் இங்கே நிறுத்த முடியாது. மாற்றுவதற்காக எங்கள் குழுவிடம் அனுப்புகிறோம்.",
    },
    "after_return_change": {
        "en": "Your parcel is set to go back to the seller. Only our team can change that now, so I am passing this to them.",
        "hinglish": "Aapka parcel seller ko wapas bhejne ke liye set hai. Ab ise sirf hamari team badal sakti hai, isliye hum ise unhe de rahe hain.",
        "hi": "आपका पार्सल विक्रेता को वापस भेजने के लिए तय है। अब इसे केवल हमारी टीम बदल सकती है, इसलिए हम इसे उन्हें दे रहे हैं।",
        "ta": "உங்கள் பார்சல் விற்பனையாளரிடம் திரும்ப அனுப்ப அமைக்கப்பட்டுள்ளது. இப்போது எங்கள் குழு மட்டுமே மாற்ற முடியும், அதனால் அவர்களிடம் அனுப்புகிறோம்.",
    },
    "paused": {
        "en": "Thank you. A person from our team will reply to you here shortly.",
        "hinglish": "Dhanyavaad. Hamari team ka ek vyakti jaldi hi yahan jawab dega.",
        "hi": "धन्यवाद। हमारी टीम का एक व्यक्ति जल्द ही यहाँ जवाब देगा।",
        "ta": "நன்றி. எங்கள் குழுவைச் சேர்ந்த ஒருவர் விரைவில் இங்கே பதில் அளிப்பார்.",
    },
    "with_cash": {"en": "with {cod} in cash", "hinglish": "{cod} cash ke saath", "hi": "{cod} नकद के साथ",
                  "ta": "{cod} பணத்துடன்"},
    "booked_menu": {
        "en": "Your delivery is booked for {date}, {slot}. To change it, reply 4 for a person.",
        "hinglish": "Aapki delivery {date}, {slot} ke liye book hai. Badalne ke liye 4 likhiye, ek vyakti madad karega.",
        "hi": "आपकी डिलीवरी {date}, {slot} के लिए बुक है। बदलने के लिए 4 लिखें, एक व्यक्ति मदद करेगा।",
        "ta": "உங்கள் டெலிவரி {date}, {slot} பதிவாகிவிட்டது. மாற்ற 4 என்று அனுப்புங்கள், ஒருவர் உதவுவார்.",
    },
    "returned_menu": {
        "en": "Your parcel is going back to the seller. To change that, reply 4 for a person.",
        "hinglish": "Aapka parcel seller ko wapas ja raha hai. Badalne ke liye 4 likhiye, ek vyakti madad karega.",
        "hi": "आपका पार्सल विक्रेता को वापस जा रहा है। बदलने के लिए 4 लिखें, एक व्यक्ति मदद करेगा।",
        "ta": "உங்கள் பார்சல் விற்பனையாளரிடம் திரும்பச் செல்கிறது. மாற்ற 4 என்று அனுப்புங்கள், ஒருவர் உதவுவார்.",
    },
    "noted_after_saving": {
        "en": "Noted. Your change is being saved now; I'll confirm the delivery time as soon as it is done.",
        "hinglish": "Theek hai. Aapka badlav abhi save ho raha hai; hote hi main delivery ka samay confirm karunga.",
        "hi": "ठीक है। आपका बदलाव अभी सहेजा जा रहा है; होते ही मैं डिलीवरी का समय पक्का करूँगा।",
        "ta": "சரி. உங்கள் மாற்றம் இப்போது சேமிக்கப்படுகிறது; முடிந்ததும் டெலிவரி நேரத்தை உறுதிப்படுத்துகிறேன்.",
    },
    "ask_full_line": {
        "en": "Please send the full address line again: house number and street.",
        "hinglish": "Kripya poori address line dobara bhejiye: makaan number aur gali/road.",
        "hi": "कृपया पूरी पता लाइन फिर से भेजें: मकान नंबर और गली/सड़क।",
        "ta": "முழு முகவரி வரியை மீண்டும் அனுப்புங்கள்: வீட்டு எண் மற்றும் தெரு.",
    },
    "ask_stop": {
        "en": "Should we stop messaging you about this order? If yes, reply STOP. Your parcel is not affected by this.",
        "hinglish": "Kya hum is order ke baare mein message bhejna band kar dein? Haan to STOP likhiye. Isse aapke parcel par koi asar nahi padega.",
        "hi": "क्या हम इस ऑर्डर के बारे में संदेश भेजना बंद कर दें? हाँ तो STOP लिखें। इससे आपके पार्सल पर कोई असर नहीं पड़ेगा।",
        "ta": "இந்த ஆர்டர் பற்றி செய்தி அனுப்புவதை நிறுத்தவா? ஆம் என்றால் STOP என்று அனுப்புங்கள். இதனால் உங்கள் பார்சலுக்கு எந்த பாதிப்பும் இல்லை.",
    },
    "condolence": {
        "en": "I am very sorry for your loss. You don't need to do anything now. Someone from our team will take care of this parcel and contact you only if needed.",
        "hinglish": "Aapke nuksaan ke liye hamein bahut dukh hai. Abhi aapko kuch karne ki zaroorat nahi. Hamari team is parcel ka dhyan rakhegi aur zaroorat hone par hi aapse baat karegi.",
        "hi": "आपके दुख में हम आपके साथ हैं। अभी आपको कुछ करने की ज़रूरत नहीं है। हमारी टीम इस पार्सल का ध्यान रखेगी और ज़रूरत होने पर ही आपसे संपर्क करेगी।",
        "ta": "உங்கள் இழப்புக்கு மிகவும் வருந்துகிறோம். இப்போது நீங்கள் எதுவும் செய்ய வேண்டாம். எங்கள் குழு இந்த பார்சலை கவனித்துக்கொள்ளும், தேவைப்பட்டால் மட்டும் உங்களை தொடர்பு கொள்ளும்.",
    },
    "already_done": {
        "en": "This is already arranged, so there is nothing more you need to do. If something is wrong, write 'person' and someone from our team will help.",
        "hinglish": "Yeh pehle se ho gaya hai, aapko aur kuch karne ki zaroorat nahi. Agar kuch galat hai to 'person' likhiye, hamari team madad karegi.",
        "hi": "यह पहले से हो गया है, आपको और कुछ करने की ज़रूरत नहीं। अगर कुछ गलत है तो 'person' लिखिए, हमारी टीम मदद करेगी।",
        "ta": "இது ஏற்கனவே செய்யப்பட்டுவிட்டது, நீங்கள் வேறு எதுவும் செய்ய வேண்டாம். ஏதாவது தவறு என்றால் 'person' என்று எழுதுங்கள், எங்கள் குழு உதவும்.",
    },
    "opted_out": {
        "en": "Okay. You will not get any more messages from us about this order.",
        "hinglish": "Theek hai. Is order ke baare mein aapko ab koi message nahi aayega.",
        "hi": "ठीक है। इस ऑर्डर के बारे में अब आपको कोई संदेश नहीं आएगा।",
        "ta": "சரி. இந்த ஆர்டர் பற்றி இனி எங்களிடமிருந்து எந்தச் செய்தியும் வராது.",
    },
    # ---------------------------------------------------------------- short answers, then back to the open question
    "sorry_dispute": {
        "en": "Sorry about that. I have noted that the courier did not reach you, and our team will check it. Let's still get your parcel to you.",
        "hinglish": "Iske liye maaf kijiye. Maine note kar liya hai ki courier aap tak nahi pahuncha, hamari team ise check karegi. Chaliye, aapka parcel phir bhi aap tak pahunchate hain.",
        "hi": "इसके लिए माफ़ कीजिए। मैंने नोट कर लिया है कि कूरियर आप तक नहीं पहुँचा, हमारी टीम इसे जाँचेगी। चलिए, आपका पार्सल फिर भी आप तक पहुँचाते हैं।",
        "ta": "மன்னிக்கவும். கூரியர் உங்களை அடையவில்லை என்று குறித்துக்கொண்டேன், எங்கள் குழு இதைச் சரிபார்க்கும். உங்கள் பார்சலை உங்களிடம் சேர்ப்போம்.",
    },
    "answer_otp": {
        "en": "You don't need to give us an OTP in this chat. Share an OTP only with the rider at your door, after you have the parcel in hand.",
        "hinglish": "Is chat mein humein koi OTP dene ki zarurat nahi hai. OTP sirf darwaze par aaye rider ko dein, parcel haath mein aane ke baad.",
        "hi": "इस चैट में हमें कोई OTP देने की ज़रूरत नहीं है। OTP सिर्फ़ दरवाज़े पर आए राइडर को दें, पार्सल हाथ में आने के बाद।",
        "ta": "இந்த உரையாடலில் எங்களுக்கு OTP தேவையில்லை. பார்சல் கையில் கிடைத்த பிறகு, வாசலில் உள்ள ரைடரிடம் மட்டும் OTP-யைச் சொல்லுங்கள்.",
    },
    "answer_link_real": {
        "en": "Yes, the payment link in this chat is from us. Please pay only through that link, never to anyone's personal UPI or QR.",
        "hinglish": "Haan, is chat ka payment link humara hai. Kripya sirf usi link se pay karein, kisi ke personal UPI ya QR par kabhi nahi.",
        "hi": "हाँ, इस चैट का भुगतान लिंक हमारा है। कृपया सिर्फ़ उसी लिंक से भुगतान करें, किसी के निजी UPI या QR पर कभी नहीं।",
        "ta": "ஆம், இந்த உரையாடலில் உள்ள கட்டண இணைப்பு எங்களுடையது. அந்த இணைப்பு வழியாக மட்டுமே செலுத்துங்கள், யாருடைய தனிப்பட்ட UPI அல்லது QR-க்கும் வேண்டாம்.",
    },
    "answer_scam": {
        "en": "This is a real message from Dellivery about your {brand} parcel. We will never ask for an OTP, PIN or card number.",
        "hinglish": "Yeh Dellivery ka asli message hai, aapke {brand} parcel ke baare mein. Hum kabhi OTP, PIN ya card number nahi maangte.",
        "hi": "यह आपके {brand} पार्सल के बारे में Dellivery का असली संदेश है। हम कभी OTP, PIN या कार्ड नंबर नहीं माँगते।",
        "ta": "இது உங்கள் {brand} பார்சல் பற்றிய Dellivery-யின் உண்மையான செய்தி. நாங்கள் ஒருபோதும் OTP, PIN அல்லது கார்டு எண் கேட்க மாட்டோம்.",
    },
    "answer_bot": {
        "en": "Yes, I am Dellivery's automatic assistant. If you prefer a person from our team, just type \"person\".",
        "hinglish": "Haan, main Dellivery ka automatic assistant hoon. Agar aap hamari team ke kisi person se baat karna chahte hain, toh \"person\" likhiye.",
        "hi": "हाँ, मैं Dellivery का ऑटोमैटिक सहायक हूँ। अगर आप हमारी टीम के किसी व्यक्ति से बात करना चाहें, तो \"person\" लिखिए।",
        "ta": "ஆம், நான் Dellivery-யின் தானியங்கி உதவியாளர். எங்கள் குழுவில் ஒருவரிடம் பேச விரும்பினால், \"person\" என்று எழுதுங்கள்.",
    },
    "answer_amount": {
        "en": "The amount to pay is {cod}, cash on delivery.",
        "hinglish": "Aapko {cod} dene hain, cash on delivery.",
        "hi": "आपको {cod} देने हैं, कैश ऑन डिलीवरी।",
        "ta": "செலுத்த வேண்டிய தொகை {cod}, டெலிவரியின் போது பணம்.",
    },
    "answer_where": {
        "en": "Your {brand} parcel is still with our courier after the delivery attempt. It will come on the day you choose.",
        "hinglish": "Aapka {brand} parcel delivery attempt ke baad abhi hamare courier ke paas hai. Aap jo din chunenge, us din aayega.",
        "hi": "आपका {brand} पार्सल डिलीवरी की कोशिश के बाद अभी हमारे कूरियर के पास है। आप जो दिन चुनेंगे, उस दिन आएगा।",
        "ta": "உங்கள் {brand} பார்சல் டெலிவரி முயற்சிக்குப் பிறகு இன்னும் எங்கள் கூரியரிடம் உள்ளது. நீங்கள் சொல்லும் நாளில் வரும்.",
    },
    "answer_contents": {
        "en": "I can't see what is inside. It is your order from {brand}.",
        "hinglish": "Main andar ka saamaan nahi dekh sakta. Yeh aapka {brand} ka order hai.",
        "hi": "मैं अंदर का सामान नहीं देख सकता। यह आपका {brand} का ऑर्डर है।",
        "ta": "உள்ளே என்ன இருக்கிறது என்று என்னால் பார்க்க முடியாது. இது {brand}-இல் நீங்கள் செய்த ஆர்டர்.",
    },
    "answer_open_first": {
        "en": "I don't know if {brand} allows opening the parcel before paying. A person from our team can check: type \"person\".",
        "hinglish": "Mujhe pata nahi ki {brand} pay karne se pehle parcel kholne deta hai ya nahi. Hamari team ka person check kar sakta hai: \"person\" likhiye.",
        "hi": "मुझे नहीं पता कि {brand} भुगतान से पहले पार्सल खोलने देता है या नहीं। हमारी टीम का कोई व्यक्ति देख सकता है: \"person\" लिखिए।",
        "ta": "பணம் செலுத்தும் முன் பார்சலைத் திறக்க {brand} அனுமதிக்கிறதா என்று எனக்குத் தெரியாது. எங்கள் குழுவில் ஒருவர் பார்க்கலாம்: \"person\" என்று எழுதுங்கள்.",
    },
    "answer_upi_courier": {
        "en": "I can't promise the courier will take UPI at the door. You can pay online now instead: say \"pay online\" and we will send a payment link.",
        "hinglish": "Main promise nahi kar sakta ki courier door par UPI lega. Aap abhi online pay kar sakte hain: \"online pay\" likhiye, hum payment link bhejenge.",
        "hi": "मैं वादा नहीं कर सकता कि कूरियर दरवाज़े पर यूपीआई लेगा। आप अभी ऑनलाइन भुगतान कर सकते हैं: \"ऑनलाइन भुगतान\" लिखिए, हम लिंक भेजेंगे।",
        "ta": "கூரியர் வாசலில் UPI ஏற்பார் என்று உறுதி சொல்ல முடியாது. இப்போதே ஆன்லைனில் செலுத்தலாம்: \"ஆன்லைன்\" என்று எழுதுங்கள், கட்டண இணைப்பை அனுப்புவோம்.",
    },
    "answer_someone_else": {
        "en": "I can't confirm who else may receive it. A person from our team can check: type \"person\".",
        "hinglish": "Main confirm nahi kar sakta ki aur kaun parcel le sakta hai. Hamari team ka person check kar sakta hai: \"person\" likhiye.",
        "hi": "मैं पक्का नहीं कह सकता कि और कौन पार्सल ले सकता है। हमारी टीम का कोई व्यक्ति देख सकता है: \"person\" लिखिए।",
        "ta": "வேறு யார் வாங்கலாம் என்று என்னால் உறுதி சொல்ல முடியாது. எங்கள் குழுவில் ஒருவர் பார்க்கலாம்: \"person\" என்று எழுதுங்கள்.",
    },
    "back_yes": {
        "en": "Shall I go ahead with the plan above? Reply YES, or tell me what to change.",
        "hinglish": "Kya upar wala plan pakka karein? YES likhiye, ya bataiye kya badalna hai.",
        "hi": "क्या ऊपर वाला प्लान पक्का करें? हाँ लिखिए, या बताइए क्या बदलना है।",
        "ta": "மேலே உள்ள திட்டத்தைத் தொடரலாமா? ஆம் என்று பதில் அனுப்புங்கள், அல்லது என்ன மாற்ற வேண்டும் என்று சொல்லுங்கள்.",
    },
    "back_cod": {
        "en": "Would you like to pay online, or should we come again on another day?",
        "hinglish": "Kya aap online pay karenge, ya hum kisi aur din aayein?",
        "hi": "क्या आप ऑनलाइन भुगतान करेंगे, या हम किसी और दिन आएँ?",
        "ta": "ஆன்லைனில் செலுத்துகிறீர்களா, அல்லது வேறு ஒரு நாளில் வரட்டுமா?",
    },
    "back_refused": {
        "en": "Should we try again on another day, or return the parcel to the seller?",
        "hinglish": "Kya hum kisi aur din dobara laayein, ya parcel seller ko wapas bhej dein?",
        "hi": "क्या हम किसी और दिन दोबारा लाएँ, या पार्सल विक्रेता को वापस भेज दें?",
        "ta": "வேறு ஒரு நாளில் மீண்டும் கொண்டு வரட்டுமா, அல்லது விற்பனையாளருக்குத் திருப்பி அனுப்பட்டுமா?",
    },
    "youre_welcome": {
        "en": "You're welcome! Your delivery is booked.",
        "hinglish": "Aapka swagat hai! Aapki delivery book ho gayi hai.",
        "hi": "आपका स्वागत है! आपकी डिलीवरी बुक हो गई है।",
        "ta": "நன்றி! உங்கள் டெலிவரி பதிவு செய்யப்பட்டுள்ளது.",
    },
    "after_booking_change": {
        "en": "Sorry about that. A booked delivery can only be changed by our team, so I am passing this to a person. They will reply here soon.",
        "hinglish": "Maaf kijiye. Book hui delivery sirf hamari team badal sakti hai, isliye main yeh ek person ko de raha hoon. Woh jaldi yahan reply karenge.",
        "hi": "माफ़ कीजिए। बुक हुई डिलीवरी सिर्फ़ हमारी टीम बदल सकती है, इसलिए मैं यह एक व्यक्ति को दे रहा हूँ। वे जल्द यहाँ जवाब देंगे।",
        "ta": "மன்னிக்கவும். பதிவு செய்த டெலிவரியை எங்கள் குழு மட்டுமே மாற்ற முடியும், எனவே இதை ஒருவரிடம் ஒப்படைக்கிறேன். அவர்கள் விரைவில் இங்கே பதில் அளிப்பார்கள்.",
    },
    "handoff": {
        "en": "I am passing this to a person from our team. They will reply here soon.",
        "hinglish": "Main yeh hamari team ke ek vyakti ko de raha hoon. Woh jaldi yahan reply karenge.",
        "hi": "मैं यह हमारी टीम के एक व्यक्ति को दे रहा हूँ। वे जल्द यहाँ जवाब देंगे।",
        "ta": "இதை எங்கள் குழுவில் ஒருவரிடம் ஒப்படைக்கிறேன். அவர்கள் விரைவில் இங்கே பதில் அளிப்பார்கள்.",
    },
    "what_change": {
        "en": "No problem. What would you like instead? You can tell me a day and time, or ask us to return the parcel.",
        "hinglish": "Koi baat nahi. Aap kya chahenge? Din aur time bataiye, ya parcel wapas bhejne ko kahiye.",
        "hi": "कोई बात नहीं। आप क्या चाहेंगे? दिन और समय बताइए, या पार्सल वापस भेजने को कहिए।",
        "ta": "பரவாயில்லை. என்ன வேண்டும்? ஒரு நாளும் நேரமும் சொல்லுங்கள், அல்லது பார்சலைத் திருப்பி அனுப்பச் சொல்லுங்கள்.",
    },
    "reminder": {
        "en": "Hi {name}, just checking: your {brand} parcel is waiting. When should we deliver? Reply with a day and time.",
        "hinglish": "Namaste {name}, aapka {brand} parcel intezaar kar raha hai. Kab deliver karein? Din aur time bataiye.",
        "hi": "नमस्ते {name}, आपका {brand} पार्सल इंतज़ार कर रहा है। कब डिलीवर करें? दिन और समय बताइए।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} பார்சல் காத்திருக்கிறது. எப்போது டெலிவரி செய்யலாம்? நாளும் நேரமும் சொல்லுங்கள்.",
    },
}


class Said(str):
    """A message in the customer's language that also knows its exact English (`.en`).

    Our replies are fixed templates, so the English is exact, not a translation. The desk reads it under
    Hindi, Hinglish and Tamil replies. Adding two Said strings keeps both languages together.
    """
    def __new__(cls, text, en=None):
        obj = super().__new__(cls, text)
        obj.en = text if en is None else en
        return obj

    def __add__(self, other):
        return Said(str(self) + str(other), self.en + getattr(other, "en", str(other)))

    def __radd__(self, other):
        return Said(str(other) + str(self), getattr(other, "en", str(other)) + self.en)

    def replace(self, old, new, *count):
        return Said(str.replace(self, old, new, *count), self.en.replace(old, new, *count))

    def strip(self, *chars):
        return Said(str.strip(self, *chars), self.en.strip(*chars))


def english(text):
    """The English twin of a message, or None when we don't know it (an old message, a person's text)."""
    return getattr(text, "en", None)


def said_join(sep, parts):
    parts = list(parts)
    return Said(str(sep).join(parts), getattr(sep, "en", str(sep)).join(getattr(p, "en", str(p)) for p in parts))


def say(key, lang, tone=None, **fields):
    """The message for this key in this language (English if missing), with its English twin.
    tone: a brand's settings; a formal brand gets a more formal greeting."""
    def render(language, values):
        text = T[key].get(language) or T[key]["en"]
        if tone:
            from app.brands import tone as apply_tone
            text = apply_tone(text, tone, language)
        return text.format(**values)
    return Said(render(lang, fields), render("en", {k: getattr(v, "en", v) for k, v in fields.items()}))


def date_words(day_text, lang):
    """'2026-12-25' -> 'Fri 25 Dec' (or the same in Hindi or Tamil)."""
    from datetime import date
    d = date.fromisoformat(day_text)
    lang = lang if lang in DAYS else "en"
    return Said(f"{DAYS[lang][d.weekday()]} {d.day} {MONTHS[lang][d.month - 1]}",
                f"{DAYS['en'][d.weekday()]} {d.day} {MONTHS['en'][d.month - 1]}")


def slot_words(slot, lang):
    return Said(SLOT_NAMES.get(lang, SLOT_NAMES["en"]).get(slot, slot), SLOT_NAMES["en"].get(slot, slot))


# The rider's fixed English lines, one per wish, and how each wish is read back to the customer.
RIDER_LINES = {
    "call_before": "Please call the customer before coming.",
    "call_on_arrival": "Please call the customer on arrival.",
    "guard": "Customer says the parcel can be left with the security guard.",
    "neighbour": "Customer says the parcel can be left with a neighbour or family member.",
    "no_bell": "Please don't ring the bell.",
    "lift": "Customer says the lift is not working.",
    "gate": "Please come to gate {n}.",
    "disputed": "Customer says nobody came last time. Please call on arrival.",
}
WISH_WORDS = {
    "call_before": {"en": "call before coming", "hinglish": "aane se pehle call karein", "hi": "आने से पहले कॉल करें", "ta": "வருவதற்கு முன் அழைப்பார்"},
    "call_on_arrival": {"en": "call on arrival", "hinglish": "pahunch kar call karein", "hi": "पहुँचकर कॉल करें", "ta": "வந்ததும் அழைப்பார்"},
    "guard": {"en": "it can be left with the security guard", "hinglish": "guard ko de sakte hain", "hi": "गार्ड को दे सकते हैं", "ta": "செக்யூரிட்டியிடம் கொடுக்கலாம்"},
    "neighbour": {"en": "it can be left with a neighbour or family member", "hinglish": "padosi ya ghar ke kisi sadasya ko de sakte hain", "hi": "पड़ोसी या परिवार के किसी सदस्य को दे सकते हैं", "ta": "பக்கத்து வீட்டினர் அல்லது குடும்பத்தினரிடம் கொடுக்கலாம்"},
    "no_bell": {"en": "don't ring the bell", "hinglish": "bell na bajayein", "hi": "घंटी न बजाएँ", "ta": "பெல் அடிக்க வேண்டாம்"},
    "lift": {"en": "the lift is not working", "hinglish": "lift kharab hai", "hi": "लिफ्ट खराब है", "ta": "லிஃப்ட் வேலை செய்யவில்லை"},
    "gate": {"en": "come to gate {n}", "hinglish": "gate {n} par aayein", "hi": "गेट {n} पर आएँ", "ta": "கேட் {n}க்கு வருவார்"},
}


def rider_line(code):
    kind, _, n = code.partition(":")
    return RIDER_LINES[kind].format(n=n)


def wish_words(code, lang):
    kind, _, n = code.partition(":")
    return Said(WISH_WORDS[kind][lang].format(n=n), WISH_WORDS[kind]["en"].format(n=n))


# Ready replies for a person who holds a chat in a language they may not read. Each one has its exact
# English. A tap only fills the box; nothing is sent until the person presses Send, and the promise
# check still runs. None of them promises a refund, a discount or free delivery.
READY = {
    "ready_hello": {"en": "Hello, we are from the delivery team. We are looking at your parcel now.",
                    "hinglish": "Namaste, hum delivery team se hain. Hum abhi aapka parcel dekh rahe hain.",
                    "hi": "नमस्ते, हम डिलीवरी टीम से हैं। हम अभी आपका पार्सल देख रहे हैं।",
                    "ta": "வணக்கம், நாங்கள் டெலிவரி குழுவிலிருந்து பேசுகிறோம். உங்கள் பார்சலை இப்போது பார்க்கிறோம்."},
    "ready_sorry": {"en": "Sorry for the trouble. We will sort this out.",
                    "hinglish": "Takleef ke liye maafi chahte hain. Hum ise theek karenge.",
                    "hi": "परेशानी के लिए माफ़ी चाहते हैं। हम इसे ठीक करेंगे।",
                    "ta": "சிரமத்திற்கு மன்னிக்கவும். இதைச் சரி செய்கிறோம்."},
    "ready_checking": {"en": "We will check with the courier and come back to you here.",
                       "hinglish": "Hum courier se pata karke yahin batate hain.",
                       "hi": "हम कूरियर से पता करके यहीं बताते हैं।",
                       "ta": "கூரியரிடம் விசாரித்து இங்கேயே சொல்கிறோம்."},
    "ready_which_day": {"en": "Which day and time suits you: morning, afternoon or evening?",
                        "hinglish": "Aapko kaunsa din aur samay theek rahega: subah, dopahar ya shaam?",
                        "hi": "आपको कौन सा दिन और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
                        "ta": "எந்த நாள், எந்த நேரம் உங்களுக்கு வசதி: காலை, மதியம் அல்லது மாலை?"},
    "ready_address": {"en": "Please send your full address: house number and street, a landmark, and the pincode.",
                      "hinglish": "Kripya poora pata bhejiye: makaan number aur gali, koi landmark, aur pincode.",
                      "hi": "कृपया पूरा पता भेजिए: मकान नंबर और गली, कोई लैंडमार्क, और पिनकोड।",
                      "ta": "முழு முகவரியை அனுப்புங்கள்: வீட்டு எண் மற்றும் தெரு, அடையாளம், பின்கோடு."},
    "ready_link": {"en": "We will send the payment link here shortly.",
                   "hinglish": "Hum payment link thodi der mein yahin bhejte hain.",
                   "hi": "हम पेमेंट लिंक थोड़ी देर में यहीं भेजते हैं।",
                   "ta": "பணம் செலுத்தும் இணைப்பை விரைவில் இங்கே அனுப்புகிறோம்."},
    "ready_thanks": {"en": "Thank you. Have a good day.",
                     "hinglish": "Dhanyavaad. Aapka din achha rahe.",
                     "hi": "धन्यवाद। आपका दिन शुभ हो।",
                     "ta": "நன்றி. இனிய நாள்."},
}


def ready_replies(lang):
    return [{"key": k, "text": v.get(lang, v["en"]), "en": v["en"]} for k, v in READY.items()]
