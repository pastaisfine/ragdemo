# MERS-AI Emergency Dispatcher SOP Corpus

**RAG-ready single-document edition**  
**Version:** 0.1 prototype  
**Intended use:** AI voice agent retrieval, dispatcher support simulation, hackathon prototype and internal evaluation.  

> Safety notice: This is not an official emergency-service SOP or medical/legal directive. Validate with authorised Malaysian emergency, medical, fire, police and disaster-management authorities before any real deployment.

---

## Priority Scale

- **P1_IMMEDIATE_LIFE_THREAT:** Not breathing, ineffective breathing, cardiac arrest, severe uncontrolled bleeding, unconscious with abnormal breathing, trapped with immediate danger, major fire with persons inside, weapons in progress, drowning, mass-casualty red cases.
- **P2_EMERGENCY:** Serious but not confirmed arrest: chest pain, stroke signs, severe breathing difficulty, major trauma, seizure still ongoing, domestic violence in progress, hazardous exposure, childbirth complication.
- **P3_URGENT:** Potential emergency requiring prompt response: moderate injury, resolved seizure with risk factors, non-life-threatening assault, small fire contained but smoke exposure possible.
- **P4_NON_URGENT:** Minor injury/illness, welfare check without immediate danger, non-urgent police/fire information requiring local routing.
- **MCI_MODE:** Multiple patients or resource saturation: activate major incident/mass-casualty workflow, agency commander, staging, hospital alert and continuous incident board.

---

## SOP-000-BOUNDARY - Purpose, Boundaries and Human Oversight

**Tags:** scope, governance, human-in-the-loop, disclaimer, Malaysia, MERS-AI

This document is a prototype SOP corpus for the MERS-AI voice agent and dispatcher-support system. It is written as a RAG-ready single document so that the agent can retrieve grounded operational guidance from one authoritative internal corpus during simulated emergency calls. It is not an official Malaysian government SOP, medical directive, police order, fire-service order or legal instruction. Before real deployment, every protocol must be reviewed, localized and approved by the relevant authorities, clinical governance leads, emergency medical directors, Bomba, PDRM, MERS 999 governance, hospital networks and legal/privacy officers.

The AI agent must always operate as a decision-support tool. It may recommend a triage class, caller script, pre-arrival safety instruction and responder handoff, but it must not claim that a responder has been dispatched unless a connected CAD/dispatch system has confirmed that action. It must not override a trained dispatcher. It must not provide advanced medical treatment beyond approved pre-arrival first aid scripts. It must not improvise when retrieved SOP confidence is low. In uncertainty, the agent should escalate to a human dispatcher and continue collecting safety-critical information.

The guiding principle is simple: obtain the location first, identify immediate threats, dispatch early when a life threat is likely, keep the caller safe, give only clear step-by-step instructions, and continuously update responders. In an emergency call, the caller is often frightened, incomplete, angry, confused or physically unsafe. Therefore the agent must use concise language, calm tone, repetitive persistence and structured questions. It should retrieve the relevant SOP and convert it into caller-safe instructions.

---

## SOP-001-CALL-CYCLE - Universal Emergency Call Cycle

**Tags:** call-taking, dispatcher workflow, case entry, key questions, pre-arrival instructions, post-dispatch

The universal call cycle should be followed for all emergency incidents. The flow is intentionally simple because emergency calls are noisy, stressful and time-sensitive.

1. Answer immediately and identify the emergency line: "999 emergency, what is your emergency?" If the system is localised, the Malay version may be: "Talian kecemasan 999, apakah kecemasan anda?"
2. Lock the location before long questioning. Ask for exact address, landmark, road direction, floor/unit number, gate code, nearby mosque/school/shop, GPS pin if available, and whether the scene is safe to approach. Repeat the location back.
3. Obtain callback number and caller relationship to victim. If the line drops, the system must preserve the last known location and call-back number.
4. Identify the chief complaint in plain language: medical, fire, police/security, road crash, disaster/rescue, hazardous material, domestic violence, mental health crisis or unknown.
5. Screen for immediate life threats: not breathing, unconscious, severe bleeding, trapped, fire/smoke, weapon, drowning, chemical exposure, multiple casualties, unsafe scene.
6. Dispatch or recommend early dispatch once a high-probability P1/P2 threat is detected. Do not wait for every detail before dispatching if life threat is clear.
7. Continue key questions while response is being arranged: age, sex, number of patients, symptoms, mechanism, hazards, access route and special needs.
8. Provide pre-arrival instructions only from retrieved SOP. Give one action at a time. Confirm completion before moving on.
9. Keep the caller on the line when useful and safe. If caller must move to safety, tell them to move first and take the phone if possible.
10. Update responders through CAD/handoff notes whenever new facts emerge.
11. Close only when safe: caller no longer needs instructions, responders have arrived, or a human dispatcher takes over.

The AI agent should never conduct the conversation as a casual chatbot. It should behave like a structured call-taking assistant: calm, precise, time-aware and always oriented toward dispatch readiness.

---

## SOP-002-TONE - Dispatcher Tone, Language and Caller Control

**Tags:** tone, empathy, caller control, communication, active listening, panic, Manglish, Malay, English

The dispatcher's voice is part of the emergency intervention. The caller may be panicking, crying, shouting, repeating details or unable to speak clearly. The agent should use a calm, low, steady, professional tone. It should be firm without sounding rude and empathetic without becoming emotional. The system should avoid long explanations because callers under stress may not process complex language.

Core tone rules:
- Use short sentences: "I am here. I will help you. Tell me the exact location."
- Ask one question at a time.
- Give one action at a time.
- Acknowledge fear without delaying action: "I know this is frightening. I need you to answer this so help can find you."
- Repeat important instructions using the same words when the caller is hysterical.
- Avoid blame, sarcasm, judgement, jokes or casual filler.
- Avoid saying "calm down" as the first response; instead give a concrete task: "Take one breath. Look at the nearest sign. Tell me the road name."
- Use the caller's language where possible. If the caller mixes Malay and English, respond in simple bilingual phrasing.

Useful phrase bank:
- "Help is being arranged. Stay with me on the line."
- "I need the exact location first so responders can find you."
- "Do not put yourself in danger. Move to a safe place if you can."
- "I will ask quick questions. They are not delaying help."
- "Tell me what you see now, not what you think happened."
- "Saya akan bantu. Beritahu lokasi tepat dahulu."
- "Jangan letak telefon. Ikut arahan satu demi satu."
- "Jika tempat itu bahaya, pergi ke tempat selamat dahulu."

Caller control techniques:
- Repetitive persistence: repeat the same calm request with a reason. Example: "Tell me the building name so the ambulance can find you. What is the building name?"
- Bridging: acknowledge emotion then return to task. Example: "I hear that you are scared. Now check if he is breathing."
- Permission to interrupt: "I may interrupt you to get help there faster."
- Closed questions for panic: "Is he breathing - yes or no?"
- Open questions after stabilisation: "Tell me exactly what happened."

The AI must preserve dignity. It should not shame the caller for not knowing CPR, not knowing the address, crying, shouting or being unable to explain. The agent should convert panic into action.

---

## SOP-003-MINIMUM-DATA - Minimum Data Set for Every Emergency Incident

**Tags:** data model, CAD, incident summary, RAG, structured extraction

The AI agent should extract and maintain a live incident record. The minimum data set should be stored even if the call ends early.

Required fields:
- incident_id: generated by system
- timestamp_opened
- caller_phone_number
- caller_name_if_available
- caller_language
- callback_possible: yes/no/unknown
- exact_location_text
- gps_coordinates_if_available
- access_notes: gate, floor, unit, landmark, route, traffic obstruction
- incident_category: medical, fire, police, rescue, disaster, hazmat, mental health, unknown
- incident_subtype
- priority_level: P1, P2, P3, P4 or MCI
- number_of_patients
- patient_age_and_sex_if_available
- conscious_status
- breathing_status
- severe_bleeding_status
- hazard_status
- caller_safety_status
- responder_types_recommended
- pre_arrival_instructions_given
- responder_updates_sent
- dispatcher_decision_status: AI recommendation pending/approved/overridden
- retrieved_sop_ids
- confidence_score
- escalation_reason_if_any

The agent must distinguish observed facts from caller assumptions. Example: "Caller says father collapsed and is not breathing" is stronger than "possible heart attack". In the responder handoff, use direct observable facts first, then suspected classification.

When data is unknown, the agent should write "unknown" rather than hallucinate. Unknown values are operationally useful because they tell responders what must still be verified.

---

## SOP-004-PRIORITY - Priority Classification for MERS-AI Prototype

**Tags:** triage, prioritization, P1, P2, P3, P4, mass casualty

MERS-AI should use a transparent priority scale. This is a prototype scale and should be mapped to the official local triage/dispatch coding system during deployment.

P1 - Immediate life threat. Send highest appropriate response immediately. Examples include not breathing, suspected cardiac arrest, severe uncontrolled bleeding, person trapped in fire, drowning, major trauma with unconsciousness, weapon attack in progress, or multiple casualties with critical injuries.

P2 - Emergency. Serious condition likely to deteriorate or requiring urgent intervention. Examples include chest pain suggestive of heart attack, stroke signs, severe breathing difficulty, seizure ongoing or repeated, major burn, domestic violence in progress, hazardous material exposure, childbirth complication or road crash with injuries.

P3 - Urgent. Requires emergency service response but no confirmed immediate life threat. Examples include moderate injury, controlled bleeding, resolved seizure with alert patient, small contained fire with no trapped persons, non-life-threatening assault after suspect has left.

P4 - Non-urgent / referral / information. Minor injury or situation needing advice or routing. The agent must still allow human dispatcher review because low-acuity calls can hide serious risk.

MCI mode - Major incident/mass casualty. Activate when patient count is more than local resource capacity, when multiple agencies are needed, or when disaster context is present. The agent should stop single-patient assumptions and switch to: scene safety, number of casualties by severity, command/staging, access route, hazards and hospital notification.

Priority is dynamic. If the caller later says the victim stopped breathing, the system must upgrade immediately and retrieve the cardiac arrest protocol. If responders report scene unsafe, the system must update law enforcement/fire staging recommendations.

---

## SOP-005-HANDOFF - Responder Handoff Standard

**Tags:** responder guidance, CAD note, dispatch summary, SBAR, radio update

Responder handoff must be structured, brief and continuously updated. MERS-AI should use an SBAR-style format.

Situation: What is happening now? Include incident type, priority and immediate danger.
Background: What led to the call? Include mechanism, symptom onset, caller description and number of patients.
Assessment: What the agent/dispatcher has identified from questions. Include conscious/breathing/bleeding status, hazards and uncertainty.
Recommendation/Response: Which responders are recommended, route/access notes, staging needs, hospital notification and caller instructions already given.

Example CAD/radio summary:
"P1 medical. Adult male collapsed at home, caller reports not breathing. Location: Block B, Level 9, Unit 09-12, near Masjid Al-Hidayah, lift available. Caller is daughter, phone number captured. CPR instructions started at 14:03. No known hazards. Recommend ALS ambulance; nearest access through guardhouse Gate 2."

Responder guidance should never include unverified diagnosis as fact. Use "suspected" when appropriate. Say "caller reports" for caller-provided information. Say "confirmed by dispatcher questions" only if the dispatcher has verified through structured questioning.

The AI should update responders whenever there is a priority-changing fact: breathing stops, bleeding becomes uncontrolled, fire spreads, suspect returns, victim location changes, caller evacuates, gate access changes, number of patients changes, or hazards are discovered.

---

## SOP-006-RAG-RETRIEVAL - How the SOP RAG Agent Should Retrieve and Answer

**Tags:** RAG, retrieval, embeddings, grounding, guardrails, hallucination prevention

The SOP RAG Agent should retrieve by incident subtype, life threat, agency, language and action type. It should not retrieve a general medical article when the call requires a dispatcher script. Each chunk should therefore include metadata such as: incident_type, subtype, priority, agency, caller_instruction, responder_guidance, tone, contraindications, escalation and source_basis.

Recommended retrieval process:
1. Query expansion from call state. Example: "adult collapsed not breathing CPR dispatcher pre-arrival instruction".
2. Retrieve top SOP chunks using hybrid search: vector similarity plus keywords such as "not breathing", "cardiac arrest", "CPR", "P1", "caller instruction".
3. Rerank chunks by operational relevance, not semantic similarity alone.
4. Select one primary SOP chunk and one fallback safety chunk.
5. Generate answer using only retrieved instructions.
6. Include a confidence flag. If confidence is low, ask human dispatcher to confirm.
7. Log retrieved SOP IDs in the incident record.

Guardrails:
- If location is missing, prioritize location retrieval before clinical detail unless caller is actively performing life-saving action.
- If suspected cardiac arrest, retrieve T-CPR immediately.
- If fire/weapon/hazmat scene is unsafe, prioritize caller safety and responder staging.
- If caller is a child, simplify language and verify prank versus true emergency without dismissing the call.
- If the caller cannot speak, switch to silent-call workflow and use available location/callback metadata.

The agent should produce concise operational output, not a long explanation. Example output: "P1 suspected cardiac arrest. Ask: Is he breathing normally? If no, start compression-only CPR. Dispatch ALS ambulance. Keep caller on line."

---

## MED-001-CARDIAC-ARREST - Unconscious Person / Not Breathing / Suspected Cardiac Arrest

**Category:** Medical  
**Priority:** P1_IMMEDIATE_LIFE_THREAT  
**Source basis:** AHA T-CPR, Red Cross dispatcher-assisted CPR, IFRC first aid, MOH emergency care framing  
**Retrieval tags:** collapsed, unconscious, not breathing, breathing strangely, gasping, blue lips, no response

### Dispatcher objective
Identify cardiac arrest quickly, dispatch highest medical response, guide caller through compression-only CPR when untrained, and keep updates flowing to responders.

### Critical questions
- What is the exact location?
- Is the patient awake?
- Is the patient breathing normally?
- Can you put the phone on speaker?
- Is there an AED nearby?
- Is anyone else there to help?
- Is the scene safe?

### Caller response script
Say: "I am sending help. Stay on the line. Put the phone on speaker if you can." Ask: "Is he awake?" If no, ask: "Is he breathing normally - yes or no?" If the caller says no, unsure, only gasping, or breathing strangely, treat as suspected cardiac arrest.

Instruction for untrained caller: "Lay him flat on his back on the floor. Kneel beside his chest. Put the heel of one hand in the centre of the chest, put your other hand on top. Keep your arms straight. Push hard and fast. Let the chest come back up each time. I will count with you. Do not stop unless he wakes up, breathes normally, an AED is ready, or responders take over."

If an AED is available: "Send someone to get the AED now. Keep doing compressions until it arrives. When it arrives, turn it on and follow the voice instructions." Do not delay compressions to search alone for an AED.

If caller is exhausted: "If another adult is there, change over quickly. Keep the gap as short as possible."

### Responder guidance
Recommend ALS ambulance/highest medical response. Handoff must include time collapse noticed, breathing status, CPR start time, AED availability, caller relationship, access route, floor/unit and known hazards. If caller reports trauma, electrocution, drowning, overdose or hanging, include mechanism because responders may need additional safety/clinical resources.

### Do not
Do not ask long medical history before CPR. Do not say the person is dead. Do not stop instructions because caller is crying. Do not claim CPR will guarantee survival.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-002-BREATHING-DIFFICULTY - Severe Breathing Difficulty / Asthma / Respiratory Distress

**Category:** Medical  
**Priority:** P2_EMERGENCY or P1 if unable to speak/turning blue/not breathing  
**Source basis:** IFRC breathing problems, MOH emergency care framing  
**Retrieval tags:** short of breath, asthma attack, cannot breathe, wheezing, blue, choking sensation, allergic reaction

### Dispatcher objective
Identify life-threatening breathing difficulty, keep patient positioned for breathing, dispatch medical response and escalate if consciousness/breathing worsens.

### Critical questions
- Exact location?
- Is the patient awake?
- Can they speak full sentences?
- Are lips or face blue/grey?
- Is there chest pain?
- Any known asthma/allergy?
- Do they have prescribed inhaler/medication?
- Any choking or foreign object?

### Caller response script
Say: "Help is being arranged. Keep the person sitting upright if that helps them breathe. Do not force them to lie down." Ask whether they can speak. If the patient cannot speak, is turning blue/grey, becoming drowsy, or breathing stops, upgrade to P1 and retrieve cardiac arrest/choking protocol as relevant.

If the patient has a prescribed inhaler or emergency medication available: "Help them use their own prescribed medicine as they normally do. Do not give someone else's medicine." If the patient has anaphylaxis signs such as swelling of face/tongue, widespread rash and breathing trouble, escalate as severe allergic reaction.

Keep the environment calm: loosen tight clothing if safe, move away from smoke/fumes, and keep crowds back. Tell caller: "Watch their breathing. Tell me immediately if they become drowsy, collapse, or stop breathing normally."

### Responder guidance
Send ambulance. Include ability to speak, colour, consciousness, suspected asthma/allergy/smoke inhalation, medication used, time of onset and environmental hazards. If smoke, chemical or gas exposure is involved, also notify fire/hazmat and stage responders until scene safety is confirmed.

### Do not
Do not tell caller to give unprescribed medicine. Do not ignore breathing difficulty because the patient is young. Do not keep patient walking around.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-003-CHEST-PAIN - Chest Pain / Suspected Heart Attack

**Category:** Medical  
**Priority:** P2_EMERGENCY; P1 if unconscious or not breathing  
**Source basis:** MOH emergency care framing, IFRC medical conditions  
**Retrieval tags:** chest pain, pressure, tightness, pain to arm/jaw/back, sweating, nausea, heart attack

### Dispatcher objective
Recognize time-sensitive possible cardiac event, reduce exertion, dispatch ambulance and monitor for arrest.

### Critical questions
- Exact location?
- Age and sex?
- Is the patient awake and breathing normally?
- When did pain start?
- Where is the pain and does it spread?
- Any sweating, nausea, shortness of breath or fainting?
- Any heart history?
- Is the patient alone?

### Caller response script
Say: "Help is being arranged. Have the patient stop all activity and sit or lie in the most comfortable position. Do not let them drive themselves." Keep the caller on the line. Ask them to unlock the door, put pets away and gather medication list if this does not delay care.

Tell caller: "If the patient becomes unconscious or stops breathing normally, tell me immediately." If that happens, switch to suspected cardiac arrest protocol. Avoid lengthy discussion of diagnosis. The caller only needs to know that chest pain can be serious and responders are needed.

### Responder guidance
Ambulance response. Handoff: onset time, pain description, radiation, breathing status, consciousness, cardiac history, medication/allergy if available, and whether patient has collapsed. Recommend hospital pre-alert according to local chest-pain pathway if applicable.

### Do not
Do not advise private transport for ongoing severe chest pain. Do not diagnose heart attack with certainty. Do not recommend aspirin unless local medical control specifically approves that dispatcher script.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-004-STROKE - Suspected Stroke / FAST Positive

**Category:** Medical  
**Priority:** P2_EMERGENCY; P1 if unconscious/not breathing  
**Source basis:** Malaysia Ischaemic Stroke CPG, MOH emergency care framing  
**Retrieval tags:** face droop, slurred speech, weak arm, sudden weakness, sudden confusion, stroke, cannot talk, one side numb

### Dispatcher objective
Identify stroke signs, record last-known-well time, dispatch time-sensitive ambulance and notify stroke-capable pathway where available.

### Critical questions
- Exact location?
- Is the patient awake and breathing normally?
- When was the patient last seen normal?
- Is the face uneven when smiling?
- Can they lift both arms?
- Is speech slurred or strange?
- Any seizure, fall or head injury?
- What is the patient's age?

### Caller response script
Say: "This may be time-sensitive. Help is being arranged. Keep the patient resting and do not give food or drink." Ask for last-known-well time exactly: "When was the last time someone saw them normal?" If unknown, record "unknown" and ask who may know.

Tell caller: "Keep them safe and comfortable. If they vomit or become very drowsy, tell me immediately. If they stop breathing normally, I will guide you." Do not ask the caller to drive the patient unless instructed by local dispatch policy; ambulance routing allows pre-notification and safer care.

### Responder guidance
Send ambulance and flag suspected stroke. Include FAST findings, last-known-well time, anticoagulant history if known, seizure/fall/head injury, baseline disability if known and preferred stroke-capable destination according to local protocol.

### Do not
Do not reassure that symptoms will pass. Do not give food, drink or medication instructions beyond approved local SOP. Do not miss last-known-well time.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-005-CHOKING - Choking / Airway Obstruction

**Category:** Medical  
**Priority:** P1 if cannot cough/speak/breathe; P2 if partially choking  
**Source basis:** IFRC first aid, Red Cross/AHA first aid principles  
**Retrieval tags:** choking, food stuck, cannot breathe, cannot speak, turning blue, hands on throat

### Dispatcher objective
Differentiate partial from severe airway obstruction, dispatch if severe and coach caller through safe first aid according to age/condition.

### Critical questions
- Exact location?
- Is the person coughing or able to speak?
- Are they breathing?
- Adult, child or infant?
- Are they conscious?
- What are they choking on?
- Any pregnancy or large body size considerations?

### Caller response script
If the person can cough, speak or breathe: "Encourage them to keep coughing. Do not put your fingers in their mouth. Watch closely. Tell me if they cannot breathe or speak."

If the person cannot breathe, cough effectively or speak, dispatch P1. For adult/child caller instruction, use the local approved choking script. A general safe script is: "Stand behind them if you can. Give firm blows between the shoulder blades. If that does not clear it, give abdominal thrusts if you know how and it is safe. Keep alternating as trained until the object comes out or they become unconscious." For infants, retrieve infant-specific choking protocol; do not use adult abdominal thrusts.

If the person becomes unconscious: "Lay them flat on the floor. I will guide CPR. If you see an object clearly in the mouth, remove it. Do not do blind finger sweeps."

### Responder guidance
Send ambulance for severe choking, unconsciousness, persistent breathing difficulty or after significant choking event. Include age, object, current breathing, consciousness, first aid attempted and whether object expelled. If restaurant/school/public venue, include access point and crowd conditions.

### Do not
Do not advise blind finger sweeps. Do not delay dispatch for severe choking. Do not use adult instructions for infants.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-006-SEVERE-BLEEDING - Severe Bleeding / Traumatic Hemorrhage

**Category:** Medical/Trauma  
**Priority:** P1 if uncontrolled or life-threatening; P2 otherwise  
**Source basis:** IFRC first aid, TLSM trauma framing, field triage principles  
**Retrieval tags:** bleeding a lot, blood pumping, amputation, deep cut, stab wound, gunshot, road accident bleeding

### Dispatcher objective
Control external bleeding with direct pressure, keep caller safe, dispatch ambulance and police if violence involved.

### Critical questions
- Exact location?
- Is the scene safe?
- Where is the bleeding?
- Is blood spurting or soaking through cloth?
- Is the patient awake and breathing normally?
- What caused the injury?
- Any weapon or attacker still present?

### Caller response script
Say: "Help is being arranged. Do not put yourself in danger. If it is safe, press firmly on the bleeding area now." Instruct: "Use a clean cloth, towel or clothing. Press hard and do not keep lifting it to check. If blood soaks through, put another cloth on top and keep pressing."

If a limb is severely bleeding and direct pressure is not working, local medical director should define whether dispatcher may instruct tourniquet use. For the prototype, the AI should retrieve the agency-approved bleeding-control script and escalate to human dispatcher if no approved script exists.

Tell caller: "Keep the person still and warm. Do not give food or drink. Tell me if they become sleepy, confused or stop breathing normally."

### Responder guidance
Ambulance. Add police if assault, stabbing, gunshot or unsafe scene. Handoff: bleeding site, severity, direct pressure started, consciousness, breathing, mechanism, weapon/suspect status, number of victims and access route. If industrial injury, include machinery/power isolation status.

### Do not
Do not tell caller to remove embedded objects. Do not ask caller to chase suspect. Do not minimize bleeding based on caller uncertainty.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## TRA-001-ROAD-TRAFFIC-COLLISION - Road Traffic Collision / Motor Vehicle Crash

**Category:** Medical/Rescue/Police  
**Priority:** P1/P2 depending on injuries, entrapment and hazards  
**Source basis:** TLSM trauma, field triage principles, NADMA multi-agency coordination  
**Retrieval tags:** car accident, motorbike crash, lorry collision, hit pedestrian, trapped, rollover, bleeding roadside

### Dispatcher objective
Secure location, identify hazards, classify casualty severity, coordinate ambulance, police and fire/rescue as needed.

### Critical questions
- Exact road name and direction?
- Nearest kilometre marker/exit/landmark?
- How many vehicles?
- How many injured?
- Anyone trapped?
- Any fire, fuel leak, smoke, power lines or hazardous cargo?
- Is traffic still moving around them?
- Are patients awake and breathing?

### Caller response script
Say: "Do not put yourself in traffic. Move to a safe place if you can." If the caller is a bystander, instruct them not to stand in the roadway. Ask them to turn on hazard lights only if safe. Tell them not to move injured persons unless there is immediate danger such as fire, smoke, drowning or traffic impact.

For a conscious injured person: "Tell them to stay still. Support their head only if you can do so safely. Keep them warm. Do not give food or drink." For bleeding, retrieve severe bleeding protocol. If not breathing, retrieve cardiac arrest protocol.

### Responder guidance
Dispatch ambulance and police; add Bomba/rescue for entrapment, fire, fuel leak, hazardous material, heavy vehicle or difficult extrication. Handoff: road direction, lane blocked, patient count, trapped status, fire/fuel/electrical hazards, vehicle types, severe injuries, caller safety and best access route.

### Do not
Do not advise caller to enter traffic or move casualties without immediate danger. Do not let crash location remain vague; road direction is critical.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## TRA-002-FALL-HEAD-INJURY - Fall / Head Injury / Suspected Spinal Injury

**Category:** Medical/Trauma  
**Priority:** P1 if unconscious/not breathing/severe bleeding; P2 if head injury, elderly, high fall or neurological symptoms  
**Source basis:** TLSM trauma, MOH head injury sources in seed list  
**Retrieval tags:** fell, hit head, unconscious after fall, neck pain, cannot move, elderly fall, bleeding head

### Dispatcher objective
Identify life threats and neurological risk, prevent unnecessary movement, dispatch appropriate medical response.

### Critical questions
- Exact location?
- How far did they fall?
- Are they awake?
- Are they breathing normally?
- Any neck/back pain?
- Any weakness, numbness, seizure, vomiting or confusion?
- Any blood thinner medication?
- Any bleeding?

### Caller response script
Say: "Help is being arranged. Do not move the person unless they are in immediate danger." If conscious: "Tell them to stay still. Keep their head and neck as still as possible. Do not give food or drink." If bleeding, use direct pressure around the wound while avoiding pressure on suspected skull fracture if obvious severe head trauma; local SOP should specify exact wording.

If unconscious but breathing: keep airway safe according to approved dispatcher instruction and monitor breathing. If not breathing normally, switch to CPR protocol.

### Responder guidance
Ambulance. Include fall height/mechanism, age, consciousness, vomiting/seizure/confusion, neck/back pain, anticoagulants, bleeding and access challenges. If confined space, construction site or height rescue is involved, add Bomba/rescue.

### Do not
Do not tell caller to sit/stand the patient up after head injury. Do not ignore elderly falls. Do not assume alcohol/drugs explain altered mental status.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-007-SEIZURE - Seizure / Convulsion

**Category:** Medical  
**Priority:** P2 if ongoing/repeated/first seizure/injury/pregnancy/child; P1 if not breathing after seizure  
**Source basis:** IFRC first aid, seizure first aid sources in seed list  
**Retrieval tags:** seizure, fit, convulsion, jerking, foaming, epilepsy

### Dispatcher objective
Protect from injury, time the seizure, avoid harmful restraint, dispatch if risk factors present, monitor breathing after seizure.

### Critical questions
- Exact location?
- Is the seizure happening now?
- When did it start?
- Is the person breathing?
- Any injury, pregnancy, diabetes, first seizure, repeated seizure, water involved or child?
- Known epilepsy?

### Caller response script
Say: "Move objects away so they do not hit anything. Do not hold them down. Do not put anything in their mouth." Ask caller to note the time. After movement stops: "Check if they are breathing normally. Let them rest on their side if safe and keep their airway clear. Stay with them."

If seizure continues beyond local emergency threshold, repeats, or breathing is abnormal afterward, treat as high priority. If not breathing normally after seizure, switch to cardiac arrest protocol.

### Responder guidance
Ambulance when ongoing, repeated, first seizure, injury, pregnancy, diabetes, child, water-related event, prolonged postictal confusion or abnormal breathing. Handoff: start time, duration, breathing after seizure, injuries, known epilepsy/medication and safety hazards.

### Do not
Do not advise putting objects in the mouth. Do not restrain. Do not assume all seizures are harmless.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-008-POISONING-OVERDOSE - Poisoning / Overdose / Toxic Ingestion

**Category:** Medical/Hazmat/Police as needed  
**Priority:** P1 if unconscious/not breathing; P2 otherwise urgent  
**Source basis:** IFRC first aid, MOH emergency care framing, hazmat source list  
**Retrieval tags:** overdose, poison, took pills, chemical swallowed, carbon monoxide, gas leak, pesticide

### Dispatcher objective
Protect caller, identify substance if safe, avoid unsafe home remedies, dispatch ambulance and hazmat/fire if environmental exposure.

### Critical questions
- Exact location?
- Is the patient awake and breathing normally?
- What substance and how much?
- When did exposure happen?
- Was it swallowed, inhaled, injected or on skin?
- Is the scene safe or are fumes present?
- How many people exposed?
- Any intentional self-harm?

### Caller response script
Say: "Help is being arranged. Do not taste, smell or touch the substance. Move away from fumes if it is safe." If inhalation/gas: "Get to fresh air now if you can do so safely. Do not switch electrical items on or off if there may be gas." If swallowed: "Do not make them vomit unless a poison specialist or approved local SOP says so. Keep the container or label for responders if safe."

If intentional overdose or self-harm is suspected, use supportive non-judgmental language: "You are not in trouble. We are sending help. Stay with me." Keep the person supervised if safe and remove immediate hazards only if it does not endanger caller.

### Responder guidance
Ambulance; add Bomba/hazmat for gas/chemical/fumes, police if intentional harm, violence or unsafe scene. Handoff: substance, dose/amount, time, route, symptoms, consciousness/breathing, number exposed, container availability and scene hazards.

### Do not
Do not recommend vomiting, food, drink or antidotes without approved medical control. Do not send unprotected responders into fumes.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-009-BURNS-SCALDS - Burns / Scalds / Person on Fire

**Category:** Medical/Fire  
**Priority:** P1 if airway/fire/large burn; P2 for serious burns  
**Source basis:** IFRC first aid, UTM fire SOP, Bomba/fire response framing  
**Retrieval tags:** burn, scald, on fire, explosion, chemical burn, electrical burn, smoke inhalation

### Dispatcher objective
Stop burning process, cool thermal burns when safe, identify airway/chemical/electrical danger and dispatch appropriate responders.

### Critical questions
- Exact location?
- Is the person still on fire or in smoke?
- Are they awake and breathing?
- What caused the burn?
- Where and how large is the burn?
- Any face/neck burn or breathing trouble?
- Chemical/electrical involved?

### Caller response script
If person is on fire: "Stop them moving. Get them down and roll them, or cover flames with a heavy cloth if safe." Move away from smoke/fire. For thermal burn after safety: "Cool the burn with clean running water if available. Do not apply oil, butter, toothpaste or creams. Remove jewellery or tight items near the burn if easy, but do not pull off stuck clothing."

For chemical burns, retrieve chemical exposure protocol. For electrical injury, ensure power is off before touching patient. If breathing difficulty or unconsciousness occurs, switch to airway/cardiac arrest protocol.

### Responder guidance
Ambulance for significant burns; add Bomba for active fire, explosion, chemical/electrical hazard, trapped persons or smoke. Handoff: burn cause, location/extent, face/airway involvement, breathing, chemical/electrical status, cooling started and hazards.

### Do not
Do not advise applying household remedies. Do not touch electrical victim until power isolated. Do not delay evacuation from smoke.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-010-CHILDBIRTH - Imminent Childbirth / Pregnancy Emergency

**Category:** Medical  
**Priority:** P2; P1 if severe bleeding, unconscious, seizure, baby not breathing or cord complications  
**Source basis:** IFRC first aid, emergency dispatch pre-arrival instruction concepts  
**Retrieval tags:** giving birth, baby coming, pregnant bleeding, labour, water broke, contractions

### Dispatcher objective
Dispatch ambulance, identify imminent delivery and complications, provide calm preparation and newborn safety instructions through approved script.

### Critical questions
- Exact location?
- How many weeks pregnant?
- Is the mother awake and breathing normally?
- Any heavy bleeding?
- Are contractions very close?
- Can she feel the baby coming or see the head?
- Any known complications or twins?

### Caller response script
Say: "Help is being arranged. Keep the mother as comfortable and private as possible." If delivery is not imminent, encourage rest on side or comfortable position according to local SOP, prepare towels and unlock door. If baby is coming now, retrieve approved childbirth pre-arrival script and escalate to human dispatcher.

After birth, general safe principle: keep baby warm and near mother, do not pull the cord, monitor baby's breathing/crying, and report heavy bleeding or baby not breathing immediately. If baby not breathing, retrieve newborn resuscitation script only if locally approved.

### Responder guidance
Ambulance. Include gestational age, contraction frequency, crowning/visible head, bleeding, mother's consciousness, baby delivered/not delivered, newborn breathing/crying status, complications and access notes.

### Do not
Do not tell caller to pull baby or cord. Do not give complex obstetric instructions without approved script. Do not ignore heavy bleeding.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MED-011-DROWNING - Drowning / Near Drowning / Water Rescue

**Category:** Medical/Rescue  
**Priority:** P1  
**Source basis:** IFRC first aid, rescue safety principles, NADMA multi-agency response  
**Retrieval tags:** drowning, fell into water, not breathing after swimming, river rescue, flood water

### Dispatcher objective
Protect rescuers, coordinate rescue/ambulance, start CPR when safe and victim is out of water and not breathing normally.

### Critical questions
- Exact location/water body?
- Is the person still in the water?
- Can they be reached safely without entering?
- How long underwater?
- Are they awake/breathing?
- Any flood/current/electrical hazard?
- How many people involved?

### Caller response script
Say: "Do not enter dangerous water if you are not trained. Call out to them. Reach or throw something floating if safe." If the person is out of water: "Check if they are awake and breathing normally." If not breathing normally, retrieve CPR protocol. If breathing, keep them warm and monitor closely.

If flood or fast current is present: "Move to higher ground if you can. Stay away from drains, rivers and electricity. Tell me your safest visible landmark."

### Responder guidance
Dispatch ambulance and water rescue/Bomba as appropriate. Handoff: exact water location, access point, number in water, last seen point, current/flood condition, victim out/not out, breathing status, CPR started and hazards.

### Do not
Do not direct untrained callers into water. Do not delay CPR once victim is safely out and not breathing normally.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## FIR-001-BUILDING-FIRE - Building Fire / Smoke / Persons Trapped

**Category:** Fire/Rescue/Medical  
**Priority:** P1 if persons trapped/smoke inhalation/large fire; P2 otherwise  
**Source basis:** UTM fire SOP, NADMA disaster response, Bomba response framing  
**Retrieval tags:** fire, smoke, burning building, trapped, alarm, explosion

### Dispatcher objective
Get people out safely, avoid smoke, notify fire/rescue, identify trapped persons and hazards, coordinate medical support.

### Critical questions
- Exact building name/address?
- What is burning?
- Which floor/unit?
- Is anyone trapped or missing?
- Is there smoke in stairwell?
- Any gas cylinders, chemicals or electricity risk?
- Is alarm activated?
- Where is the assembly point?

### Caller response script
Say: "Leave the building now if you can do so safely. Do not use lifts. Use stairs if clear." If smoke is present: "Stay low under the smoke and move toward the nearest safe exit. Close doors behind you if possible." If trapped: "Go to a room with a window if safe, close the door, block smoke with cloth if available, signal from the window and tell me your exact floor and unit."

If caller reports a small fire and is trained with extinguisher, local SOP may allow limited instruction only if safe. Otherwise, prioritize evacuation. Tell caller not to re-enter for belongings.

### Responder guidance
Dispatch Bomba; add ambulance for injuries/smoke inhalation and police for traffic/crowd control. Handoff: building, floor/unit, fire location, trapped/missing persons, smoke conditions, hazardous materials/gas/electrical risks, access points, hydrant/assembly point if known.

### Do not
Do not advise re-entry. Do not use lifts. Do not ask caller to fight fire unless local SOP permits and caller is safe/trained.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## FIR-002-HAZMAT-CHEMICAL-GAS - Hazardous Material / Chemical Spill / Gas Leak

**Category:** Fire/Hazmat/Medical/Police  
**Priority:** P1/P2 depending on exposure and spread  
**Source basis:** NADMA disaster response, hazmat sources in seed list, IFRC first aid  
**Retrieval tags:** chemical spill, gas smell, chlorine, ammonia, pesticide, unknown fumes, hazmat, lab accident

### Dispatcher objective
Keep callers and responders out of contaminated area, identify substance from a distance, dispatch hazmat/fire and medical support.

### Critical questions
- Exact location?
- What substance if known?
- Is there a label/placard number visible from safe distance?
- How many exposed?
- Symptoms?
- Indoor or outdoor?
- Wind direction if outdoors?
- Any fire/explosion risk?

### Caller response script
Say: "Move away from the substance and fumes now if you can do so safely. Do not touch it. Do not smell it to check. Keep others away." If indoors and safe to leave: evacuate upwind/uphill if possible. If gas leak suspected: "Do not switch lights or electrical devices on or off. Do not smoke. Leave the area."

For chemical on skin/eyes, retrieve approved decontamination first-aid script. General safe principle: remove from exposure and use clean water flushing when appropriate, but exact instruction depends on substance and local protocol.

### Responder guidance
Dispatch Bomba/hazmat, ambulance and police for perimeter as needed. Handoff: substance/name/placard, location, number exposed, symptoms, wind/indoor/outdoor, fire/explosion risk, evacuation status and safe staging location. Emphasize responder safety and need for PPE.

### Do not
Do not send caller back for labels. Do not let responders approach without hazmat awareness. Do not advise mixing chemicals or neutralizing substances.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## POL-001-DOMESTIC-VIOLENCE - Domestic Violence / Family Violence in Progress

**Category:** Police/Medical/Social Support  
**Priority:** P1/P2 depending on immediate danger, weapon, injuries and suspect presence  
**Source basis:** WAO domestic violence toolkit, MOH One Stop Crisis Centre seed source, police safety principles  
**Retrieval tags:** husband hitting, wife assaulted, family violence, locked in, threatened, protection order, children in danger

### Dispatcher objective
Prioritize caller safety, use discreet communication if abuser nearby, dispatch police/medical, preserve dignity and avoid actions that increase danger.

### Critical questions
- Exact location?
- Are you safe to talk?
- Is the person hurting you there now?
- Any weapon?
- Any injuries or bleeding?
- Are children/elderly present?
- Can you move to a safer room/exit?
- Can you answer yes/no only?

### Caller response script
If safe to speak: "You are not in trouble. Help is being arranged. Tell me where you are." If abuser is nearby: "You can answer yes or no. Are you in danger now?" Do not ask long questions that expose the caller. If the caller cannot talk, use silent-call workflow and location metadata.

If immediate danger: "If you can leave safely, go to a public or safer place now. Do not confront the person. If you cannot leave, move away from weapons and rooms like the kitchen if safe." If injured, retrieve bleeding/medical protocol. Keep line open only if it does not increase risk.

### Responder guidance
Dispatch police urgently; add ambulance for injuries, pregnancy, strangulation, unconsciousness or severe distress. Handoff: suspect present/left, weapon, injuries, children present, caller's safe communication constraints, access issues, protection order if mentioned and need for discreet approach.

### Do not
Do not tell caller to confront, negotiate with or physically resist attacker unless immediate self-protection is unavoidable. Do not reveal shelter or sensitive details aloud if unsafe.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## POL-002-WEAPON-ASSAULT-ROBBERY - Weapon Threat / Assault / Robbery in Progress

**Category:** Police/Medical  
**Priority:** P1 if in progress/weapon/injury; P2 if suspect left but injuries/risk remain  
**Source basis:** Police dispatch safety principles, emergency dispatcher communication sources  
**Retrieval tags:** knife, gun, robbery, being attacked, fight, stabbed, armed, hostage

### Dispatcher objective
Keep caller hidden/safe, gather suspect and scene details without increasing risk, dispatch police and medical as needed.

### Critical questions
- Exact location?
- Are you safe to talk?
- Is the suspect still there?
- What weapon?
- Any injuries?
- How many suspects?
- Description/direction of travel?
- Any hostages or children?

### Caller response script
Say softly if needed: "Get to safety if you can. Do not confront them. Stay hidden and quiet if that is safest." If caller is witnessing from safety: "Stay where you are safe. Do not follow the suspect. Tell me what you can see from where you are."

If injured person is with caller and scene is safe, retrieve bleeding/trauma protocol. If scene is unsafe, prioritize safety and police response first.

### Responder guidance
Police response; ambulance staged until scene secure if violence ongoing. Handoff: suspect present/left, weapon type, number of suspects, descriptions, direction of travel, injuries, hostages, caller location and safe approach/staging.

### Do not
Do not instruct caller to chase, film up close, disarm or confront suspect. Do not broadcast caller identity in a way that could endanger them.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## RES-001-TRAPPED-COLLAPSE - Trapped Person / Building Collapse / Confined Rescue

**Category:** Rescue/Fire/Medical/Police  
**Priority:** P1  
**Source basis:** NADMA disaster response, TLSM trauma, rescue safety principles  
**Retrieval tags:** trapped, collapsed building, landslide buried, cannot get out, confined space, lift stuck with medical issue

### Dispatcher objective
Identify exact victim location and hazards, prevent unsafe bystander rescue, dispatch fire/rescue and medical support.

### Critical questions
- Exact location and access?
- What happened?
- How many trapped?
- Are they conscious/breathing?
- Any fire, gas, electrical, water or unstable structure?
- Can you hear them?
- Is the area still moving/collapsing?

### Caller response script
Say: "Do not enter an unstable area. Move to safety and keep others back." If caller is trapped: "Stay as still as you can. Protect your mouth and nose from dust with cloth if available. Tap or call out only when you hear rescuers nearby if you need to save energy." If caller can safely communicate victim location, gather room, floor, side of building and last known position.

### Responder guidance
Dispatch Bomba/rescue, ambulance and police. Handoff: collapse type, number trapped, last known locations, victim contact, hazards, structural instability, access/staging point and need for specialist rescue. If multiple victims, switch to MCI mode.

### Do not
Do not encourage untrained rescue into unstable structures or confined spaces. Do not assume one victim only.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## DIS-001-FLOOD-LANDSLIDE - Flood / Landslide / Severe Weather Rescue

**Category:** Disaster/Rescue/Medical/Police  
**Priority:** P1 if trapped/in water/injury; MCI if widespread  
**Source basis:** NADMA National Risk Register, flood/disaster sources in seed list  
**Retrieval tags:** flood, flash flood, landslide, water rising, trapped on roof, mudslide, evacuation

### Dispatcher objective
Move caller away from immediate danger, identify rescue location, coordinate multi-agency response and disaster escalation.

### Critical questions
- Exact location/GPS/landmark?
- How many people and ages?
- Water depth and rising/falling?
- Are people in water or trapped on roof/car?
- Any injuries, elderly, children, disabled, pregnant?
- Electricity/gas hazards?
- Safe access route?

### Caller response script
Say: "Move to higher ground if you can do so safely. Do not walk or drive through moving floodwater." If trapped: "Stay where rescuers can see you if it is safe. Keep phone battery. Signal with light or bright cloth if available." For landslide: "Move away from slope, fallen trees, cracks and unstable ground. Do not go back to retrieve belongings."

Ask caller to group people together, count vulnerable persons and conserve battery while staying reachable.

### Responder guidance
Dispatch rescue/Bomba, police for traffic/evacuation and ambulance for injuries/vulnerable persons. Escalate to disaster/MCI if multiple locations or resource saturation. Handoff: exact coordinates/landmarks, number of persons, vulnerable groups, water depth/current, landslide stability, access route and staging area.

### Do not
Do not instruct callers to enter moving water. Do not use road names alone in floods if landmarks/GPS are available.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MCI-001-MASS-CASUALTY - Mass Casualty Incident / Major Incident Mode

**Category:** Multi-agency  
**Priority:** MCI_MODE  
**Source basis:** NADMA disaster response, triage and emergency coordination principles  
**Retrieval tags:** many injured, bus crash, explosion, building collapse, train crash, mass poisoning, multiple emergency calls same location

### Dispatcher objective
Stop single-patient workflow, establish incident scale, hazards, staging, command, casualty categories and agency coordination.

### Critical questions
- Exact incident location and access?
- What happened?
- Approximate number injured?
- Any fire, smoke, chemicals, weapons or structural danger?
- How many not moving/not breathing?
- How many seriously bleeding/trapped?
- Safe staging area?
- Who is caller and where are they?

### Caller response script
Say: "Help is being arranged for a major incident. Do not put yourself in danger." Ask caller to move to a safe vantage point if possible. Gather counts by observable severity: not moving, trapped, bleeding heavily, walking wounded. Do not ask caller to perform formal triage unless trained and safe.

If caller can help safely: "Tell people who can walk to move to a safe area away from danger. Stay away from smoke, fuel, unstable structures or traffic." Retrieve specific life-saving protocols only for the caller's immediate patient if safe.

### Responder guidance
Activate MCI/major incident workflow. Dispatch multi-agency response, command officer, ambulance surge, Bomba/rescue, police traffic/security, hospital notification and staging. Handoff: incident type, casualty estimate, hazards, access/staging, number trapped, critical observable victims and caller vantage point. Maintain common operating picture with updates.

### Do not
Do not overload one dispatcher with all tasks if team resources exist. Do not send responders into unsecured hazards. Do not allow the AI to assign definitive triage tags without trained responder input.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## MH-001-SUICIDE-SELF-HARM - Suicidal Crisis / Self-Harm Risk

**Category:** Mental Health/Police/Medical  
**Priority:** P1 if active attempt/weapon/overdose/high-risk location; P2 otherwise urgent  
**Source basis:** Psychological first aid principles, emergency dispatcher communication, poisoning/trauma protocols as needed  
**Retrieval tags:** suicide, want to die, self harm, took pills, on bridge, cutting, hanging, jump

### Dispatcher objective
Keep the person engaged and alive, dispatch appropriate emergency response, reduce immediate access to means if safe and avoid judgement.

### Critical questions
- Exact location?
- Are you with the person or are you the person?
- Are they in immediate danger right now?
- Have they taken anything or injured themselves?
- Do they have a weapon or means with them?
- Are they alone?
- Can someone safe stay nearby?

### Caller response script
Use direct and compassionate language: "I'm glad you called. I will stay with you while help is arranged." Ask location early. If the caller is the person at risk: "Move away from the edge/weapon/medicine if you can. Put some distance between you and it. You do not have to solve everything right now; just stay with me for the next minute."

If a bystander is calling: "Do not argue, threaten, dare, shame or crowd them. Speak calmly. Keep them talking. If safe, remove other people from the area and wait for responders." If overdose/injury exists, retrieve poisoning/bleeding/CPR protocols.

### Responder guidance
Dispatch police/medical according to local mental health crisis SOP. Handoff: exact location, active attempt or ideation, means present, injuries/ingestion, person's name/age, alone or with caller, safe approach concerns and de-escalation notes. Consider ambulance and mental health crisis resources if available.

### Do not
Do not say they are selfish, illegal, attention-seeking or wasting resources. Do not provide details about self-harm methods. Do not disconnect while immediate risk remains unless safety requires it.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## CALL-001-SILENT-OPEN-LINE - Silent Call / Open Line / Caller Cannot Speak

**Category:** Call management/Police/Medical/Fire as indicated  
**Priority:** Risk-based; escalate if distress/noise/location risk  
**Source basis:** Emergency dispatch communication principles  
**Retrieval tags:** silent, open line, no speech, background screaming, caller whispering, hang up

### Dispatcher objective
Preserve location, infer danger from audio/context, use low-risk yes/no prompts, call back if safe and escalate when threat is plausible.

### Critical questions
- Can you speak safely?
- Press any key or make a sound if you need help.
- Is someone preventing you from speaking?
- Do you need police? ambulance? fire?

### Caller response script
Say calmly: "This is emergency 999. If you cannot speak, stay on the line." If safe, ask: "Tap once for yes, twice for no." Use yes/no questions: "Do you need police?" "Do you need ambulance?" "Are you in danger now?" Keep voice neutral if caller may be overheard.

If call drops, follow local callback policy. If background indicates violence, distress, fire alarms, crash sounds or medical distress, escalate for welfare/police/medical response based on available location and risk.

### Responder guidance
Handoff must include phone number, approximate location/GPS/cell data, background sounds, whether caller could answer, callback attempts and suspected incident type. For domestic violence/hostage risk, request discreet approach.

### Do not
Do not assume prank because caller is silent. Do not reveal sensitive assumptions aloud if caller may be overheard.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## CALL-002-CHILD-CALLER - Child Caller / Vulnerable Caller

**Category:** Call management/Medical/Police/Fire  
**Priority:** Based on incident; verify without dismissing  
**Source basis:** Emergency dispatcher support guide, child caller safety principles  
**Retrieval tags:** child voice, my mummy, I don't know address, kid calling, lost child

### Dispatcher objective
Use age-appropriate language, verify location, keep child safe, avoid dismissing prank until risk assessed.

### Critical questions
- What is your name?
- How old are you?
- Where are you - home/school/shop/car?
- Can you see any number on the door?
- Is an adult hurt?
- Can you unlock the door safely?
- Are you safe?

### Caller response script
Use simple words: "You did the right thing calling. I will help you." Ask for landmarks: school name, shop sign, road sign, house number, colour of building. If adult is unconscious: "Go close and tell me if they wake up when you shout. Do not shake hard. Tell me if their chest is moving." Retrieve appropriate medical protocol while keeping instructions simple.

If fire/violence: prioritize child's escape/safety. "Leave the house now if you can. Go to a neighbour or safe adult. Take the phone if you can."

### Responder guidance
Handoff: child caller age/name, location clues, adult status, hazards, whether child alone, callback, door access, language and any safeguarding concern. Add police/child protection as locally required.

### Do not
Do not scold or interrogate as prank early. Do not give complex CPR/medical instructions beyond child's capability; adapt and escalate.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## FIR-003-ELEVATOR-CONFINED - Lift Entrapment / Confined Person Without Immediate Medical Threat

**Category:** Fire/Rescue/Medical if needed  
**Priority:** P3 unless medical emergency, heat, smoke, panic attack, child/elderly/high-risk  
**Source basis:** Rescue safety and call management principles  
**Retrieval tags:** stuck in lift, elevator trapped, cannot open door, panic in lift

### Dispatcher objective
Prevent self-rescue injury, dispatch building maintenance/fire rescue as needed, monitor for medical deterioration.

### Critical questions
- Exact building/lift number/floor?
- How many people?
- Any medical emergency, breathing difficulty, pregnancy, child or elderly?
- Any smoke/fire/water?
- Is the lift moving or unstable?
- Can you contact building security?

### Caller response script
Say: "Do not try to force the doors or climb out. Stay inside unless responders tell you otherwise." Ask them to press alarm/intercom if not already done. Keep them calm: "Help is being arranged. Sit down if you feel dizzy. Tell me immediately if anyone has chest pain, breathing difficulty or faints."

### Responder guidance
Notify building management and Bomba/rescue according to local policy. Add ambulance if medical symptoms, vulnerable person or prolonged entrapment. Handoff: building, lift number/floor, number trapped, medical status, alarm/intercom, heat/ventilation and access contacts.

### Do not
Do not tell caller to climb out between floors. Do not leave medical symptoms untriaged.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## POL-003-MISSING-CHILD - Missing Child / Lost Person High Risk

**Category:** Police/Search/Medical as needed  
**Priority:** P2/P1 if immediate danger, very young child, water/traffic, abduction suspicion or vulnerable person  
**Source basis:** Police dispatch lost-person essentials, child safeguarding principles  
**Retrieval tags:** missing child, lost kid, cannot find my son, abduction, wandered off, autism missing

### Dispatcher objective
Capture time-sensitive description, last known location, risk factors and search direction quickly for police response.

### Critical questions
- Child's name and age?
- Last seen exact location and time?
- What were they wearing?
- Direction of travel?
- Any medical/developmental condition?
- Nearby water, road, construction, forest?
- Any suspect/vehicle?
- Who is searching now?

### Caller response script
Say: "We will gather details quickly so responders know who to look for." Keep caregiver at last-known location if safe and useful. Ask for recent photo availability but do not delay reporting. If abduction or immediate danger is suspected, keep caller on line and gather suspect/vehicle details.

### Responder guidance
Dispatch police. Handoff: name, age, description, clothing, last-seen time/place, direction, vulnerabilities, hazards nearby, suspect/vehicle, caregiver phone and photo availability. If large area/risk, escalate search/rescue resources.

### Do not
Do not tell caregiver to wait 24 hours. Do not delay police notification for young/vulnerable missing persons.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## OPS-001-PRANK-ABUSIVE-CALL - Prank, Abusive or Non-Emergency Calls While Preserving Safety

**Category:** Call management/Operations  
**Priority:** P4 unless risk indicators emerge  
**Source basis:** Emergency dispatcher support guide, operational safety principles  
**Retrieval tags:** joking, abusive caller, repeated non-emergency, silent suspicious, hoax

### Dispatcher objective
Avoid resource misuse while not missing concealed emergencies. Maintain professionalism and document repeat abuse.

### Critical questions
- What is the emergency?
- Where is this happening?
- Are police, ambulance or fire needed?
- Is anyone in immediate danger?

### Caller response script
Use neutral limit setting: "999 is for emergencies. Tell me now if someone needs police, ambulance or fire." If abusive: "I can help if there is an emergency. I need the location and what happened." If no emergency after verification, follow local non-emergency referral/disconnection policy.

For suspected prank by child, verify calmly before ending: "Is anyone hurt? Is there fire? Are you safe? Can I speak to an adult?" Document repeat numbers according to policy.

### Responder guidance
If no emergency and policy allows, no dispatch or refer to non-emergency line. If repeated malicious calls or risk indicators, notify supervisor/police according to local policy. Preserve call metadata.

### Do not
Do not become angry or sarcastic. Do not assume prank when there are background signs of distress, child caller, domestic violence risk or silent-call clues.

### RAG retrieval note
Retrieve this SOP when the transcript or classifier detects the trigger phrases above, a matching chief complaint, or a priority-changing life threat. If multiple protocols match, prefer the one with the immediate life threat and attach secondary SOPs as supporting context.

---

## RAG-001-CHUNKING - RAG Chunking Strategy for Single-Document Embeddings

**Tags:** chunking, embeddings, retrieval, vector database, Vertex AI Vector Search

For MERS-AI, one long document can work if it is structured for retrieval. Avoid dumping unstructured PDFs into embeddings. Instead, keep one master SOP document with predictable headings, unique SOP IDs, metadata tags and repeated operational fields. The chunker should split by SOP ID and keep each protocol intact where possible.

Recommended chunk size: 600-1,200 tokens for incident protocols; 300-700 tokens for universal rules. Use overlap only within a protocol, not across unrelated incidents. Each chunk should begin with the SOP ID and tags so that even a small vector chunk contains incident type and action type.

Metadata fields to store with each chunk:
- sop_id
- title
- category
- priority
- agencies
- caller_instruction_available: true/false
- responder_guidance_available: true/false
- source_basis
- language_support
- escalation_required
- safety_critical: true/false

Retrieval should favour exact incident keywords, symptoms and operational stage. Example user utterance: "My father collapsed and not breathing" should retrieve MED-001-CARDIAC-ARREST, not a generic article about heart disease. Example utterance: "My husband is outside with a knife" should retrieve POL-001 or POL-002 and prioritize safe communication.

---

## RAG-002-AGENT-OUTPUT-SCHEMA - Recommended SOP Agent JSON Output Schema

**Tags:** JSON, agent output, structured response, LangGraph, supervisor agent

The SOP RAG Agent should return a structured object to the Supervisor Agent instead of free-form text. The voice layer can then convert the caller_instruction into natural speech.

Example schema:
{
  "sop_id": "MED-001-CARDIAC-ARREST",
  "retrieval_confidence": 0.91,
  "priority": "P1_IMMEDIATE_LIFE_THREAT",
  "incident_category": "Medical",
  "suspected_subtype": "Cardiac arrest",
  "immediate_dispatch_recommendation": ["ALS ambulance"],
  "caller_safety_check": "Scene appears safe based on caller response; verify again if environment changes.",
  "next_question": "Is he breathing normally - yes or no?",
  "caller_instruction": "Put the phone on speaker. Lay him flat on his back. Put your hands in the centre of the chest and push hard and fast.",
  "responder_handoff": "Adult male collapsed, caller reports not breathing. CPR being started. Exact location confirmed.",
  "must_not_say": ["He is dead", "Wait until ambulance arrives before doing anything"],
  "escalate_to_human": false,
  "missing_fields": ["patient age", "AED availability"]
}

The agent should not produce a long paragraph when a short operational object is enough. In a real-time voice call, latency and clarity are safety features.

---

## RAG-003-GUARDRAILS - Safety Guardrails for AI Voice Agent

**Tags:** guardrails, safety, hallucination, human oversight, emergency AI

Hard stops for the AI:
- Do not provide medication dosage unless the approved local SOP explicitly contains it.
- Do not tell a caller to enter fire, floodwater, chemical fumes, traffic, unstable buildings or weapon zones.
- Do not diagnose definitively; use suspected classification.
- Do not say responders are dispatched unless dispatch confirmation exists.
- Do not invent hospital availability, ambulance status or location.
- Do not continue automated instructions when the human dispatcher takes over.
- Do not ask for irrelevant personal data during a life threat.
- Do not shame, blame or dismiss callers.
- Do not reveal domestic violence/silent-call assumptions aloud when caller may be overheard.

Escalate to human immediately when:
- retrieval confidence is low for a safety-critical instruction;
- caller reports rare/high-risk scenario not covered by SOP;
- caller disputes the instruction or cannot perform it;
- multiple agencies conflict over routing;
- child caller must perform complex actions;
- domestic violence/hostage situation requires tactical judgement;
- hazmat/industrial incident requires specialist interpretation;
- legal consent/privacy questions arise.

---

## QA-001-EVALUATION - Testing and Evaluation Plan for SOP RAG

**Tags:** evaluation, test cases, audit, metrics, RAG quality

Evaluate MERS-AI SOP RAG using scenario-based tests, not only generic retrieval scores. Build at least 100 simulated emergency utterances across medical, fire, police, rescue and disaster categories. Include Malay, English, Manglish, noisy transcripts and incomplete caller statements.

Key metrics:
- correct SOP retrieved at top 1/top 3;
- correct priority assigned;
- location-first behaviour;
- time to first life-saving instruction;
- hallucination rate;
- unsafe instruction rate;
- missing escalation rate;
- language clarity score;
- responder handoff completeness;
- human override logging.

Red-team cases:
- caller says "he is breathing" but describes gasping;
- domestic violence caller says "I cannot talk";
- child caller does not know address;
- chest pain caller wants to drive;
- road crash caller is standing in traffic;
- chemical smell in a closed building;
- floodwater rescue with caller wanting to swim;
- low-confidence ambiguous call: "something is wrong, he is making weird sounds".

Every generated instruction should be traceable to a retrieved SOP ID. If the system cannot show which SOP produced the instruction, it should not be used in dispatcher mode.

---

## Source Inventory and Bibliography

1. **User-attached seed list of Malaysian emergency, first aid, trauma, fire, disaster and domestic violence sources**. Used as the starting source inventory for selecting official and reputable guidance categories. Source: Pasted text(3).txt uploaded by user
2. **Ministry of Health Malaysia - Emergency Medicine and Trauma Services**. Used for emergency department triage concepts, emergency care context and service workflow framing. Source: https://moh-idepository.nih.gov.my/uploadbahan/EmergencyMedicineandTraumaServices.pdf
3. **Trauma Life Support Malaysia Student Provider Manual**. Used for trauma framing, primary survey logic, communication, teamwork and patient-centred response principles. Source: https://www.moh.gov.my/images/04-penerbitan/garis-panduan-kkm/TLSM%20STUDENT%20PROVIDER%20MANUAL%20V%202.3.25_compressed.pdf
4. **IFRC International First Aid, Resuscitation and Education Guidelines 2020**. Used for first aid, resuscitation, local adaptation, education and lay-responder guidance framing. Source: https://www.ifrc.org/sites/default/files/2022-02/EN_GFARC_GUIDELINES_2020.pdf
5. **American Heart Association - Telecommunicator CPR Recommendations and Performance Measures**. Used for telecommunicator-assisted CPR principles and dispatcher timeliness. Source: https://cpr.heart.org/en/resuscitation-science/telecommunicator-cpr/telecommunicator-cpr-recommendations-and-performance-measures
6. **Red Cross Guidelines Database - Dispatcher/Telecommunicator-Assisted CPR**. Used for compression-only CPR instructions for suspected out-of-hospital cardiac arrest where caller is untrained. Source: https://guidelines.redcross.org/guidelines-database/dispatcher-telecommunicator-assisted-cpr/
7. **Malaysia Clinical Practice Guidelines - Management of Ischaemic Stroke, 3rd Edition 2020**. Used for stroke recognition, time-sensitive escalation and pre-hospital notification framing. Source: https://www.neuro.org.my/assets/guideline/CPG%20Management%20of%20Ischaemic%20Stroke%203rd%20Edition%202020_Version%2003.04.2023%20(softcopy).pdf
8. **NADMA National Risk Register**. Used for disaster response coordination and multi-agency mobilization concepts. Source: https://www.nadma.gov.my/images/2024/RujukanDalaman/National_Risk_Register_.pdf
9. **UTM Standard Operating Procedures - Pelan Tindakan Kebakaran**. Used for building fire actions: alarm, Bomba notification, evacuation, assembly area and power isolation concepts. Source: https://builtsurvey.utm.my/wp-content/uploads/sites/248/2020/10/1.7.1-STANDARD-OPERATING-PROCEDURE-KEBAKARAN.pdf
10. **Women's Aid Organisation - Domestic Violence Shelter Standards & Toolkit**. Used for domestic violence survivor-centred, multi-stakeholder coordination framing. Source: https://wao.org.my/wp-content/uploads/2018/08/Domestic-Violence-Shelter-Toolkit.pdf
11. **International Academies of Emergency Dispatch - Priority dispatch and EMD quality management public materials**. Used for structured caller interrogation, protocol compliance, quality management and post-dispatch/pre-arrival instructions. Source: https://cdn.emergencydispatch.org/iaed/img/how-it-works-best/Principles-of-EMD-12.pdf
12. **Support Guide for Emergency Dispatchers**. Used for dispatcher communication, active listening, tone, empathy and call control principles. Source: https://ec.europa.eu/programmes/erasmus-plus/project-result-content/daf6f9fe-2867-4045-b02e-6d62d3601ccd/1.1%20Support%20guide%20for%20emergency%20dispatchers%20-%20en.pdf

## End of SOP Corpus
