# Pin-drop requirements, grounded in the corpus

Generated 2026-09-06T07:04:47+02:00 by `pipeline/requirements.py`. A requirement is admitted only with evidence from the `matts_off_road_recovery` tenant; counts are of transcript matches in recovery-job videos (860), each linked to its second. The pain point they serve is the one the research ranked first: the caller's position and the facts of the job reaching Matt intact. Matt's own request page (morrrescue.com) is quoted where it applies.

| id | kind | requirement | evidence | videos | satisfied by |
|---|---|---|---|---|---|
| P01 | location | The location reaches Matt as the caller's phone's own fix, not as a street address, a description or a hand-dropped pin: callers describe the wrong place, pins land hundreds of yards to a mile off, and his own request form asks for a postal address of a vehicle in the desert. | 8 | 8 | GET /locate/{token} captures navigator.geolocation; POST /api/pins; test_p01 |
| P02 | location | Every fix is stored with its accuracy radius and time; later fixes form a trail; a fix older than fifteen minutes is shown as last known, not as current. | 103 | 93 | pin.accuracy_m, pin.fixed_at, trail, latest.last_known; test_p02 |
| P03 | location | The first fix goes out the moment the page has it, before any typing, and the page keeps sending while it stays open, because signal is lost in the places people get stuck. | 10 | 10 | locate page auto-send on first fix + watchPosition; test_p03 |
| P04 | location | When the phone gives no fix, the caller can describe where they are and read their coordinates aloud, and the job still exists. | 4 | 4 | described_location, coordinates read-out, 422 only when both are missing; test_p04 |
| P05 | information | Pictures of the situation travel with the pin, up to three per send, the way his own form asks for three; the picture is how he judges the job before driving. | 40 | 39 | up to 3 photos per POST, magic-byte checked, 8 MB each; test_p05 |
| P06 | information | The caller states the vehicle (year, make, model), its drivetrain, and whether four-wheel drive actually works; the job is planned from that. | 488 | 322 | fields vehicle, drivetrain, fwd_works; test_p06 |
| P07 | information | The caller states what the vehicle is in and how it sits: sand, mud, snow, water, rocks, a wash, high-centered, rolled, off the edge. | 1028 | 564 | field stuck_in with the corpus's own categories; test_p07 |
| P08 | information | The caller states whether the vehicle runs and can move under its own power, because a tow and a pull are different jobs. | 235 | 167 | field runs; test_p08 |
| P09 | information | The caller states how far they are from pavement and which road or trail they came in on, because the way in decides which truck goes. | 103 | 90 | fields distance_from_pavement, road_in; test_p09 |
| P10 | safety | The caller states who is with the vehicle (how many, children, elderly), whether they have water and shade or heat, and how long they have been there, so the dispatcher can judge urgency. | 366 | 247 | fields people, children, water, exposure, stuck_since; test_p10 |
| P11 | information | The caller states whether there is a trailer or load and whether someone stays with the vehicle and where the keys are. | 69 | 60 | fields trailer, attended, keys; test_p11 |
| P12 | information | The caller states what they already tried, because digging, jacking and wheel-spinning change what gear is needed and how deep it now is. | 77 | 69 | field tried; test_p12 |
| P13 | relay | The person on the phone is often not the person with the vehicle: the link can be forwarded and each pin records who set it. | 6 | 5 | reported_by self|relay, forward instruction on the page; test_p13 |
| P14 | send | Sending the link is one tap for the dispatcher: the text is prefilled and opens the phone's messaging app, replacing the typed 'this is Matt please send me your location and a picture of the situation'. | 40 | 39 | POST /api/intake returns text + sms: deep link; dispatch page one-tap; test_p14 |
| P15 | send | What the caller sends reaches Matt as one job card: on the dispatch page live, by email the moment a pin lands when an address is configured, and as a one-tap text for the driver with the navigation link, because the operator drives to the pin. | 13 | 12 | GET /dispatch, email notification, GET /api/pins/{token}/summary; test_p15 |
| P16 | send | The caller leaves a callback number and consents to texts, the two things his existing form already requires. | 55 | 46 | fields callback, sms_consent; test_p16 |

## Constraints from the ask and the engineering rules (not from the corpus)

- **C01** Persistent public hostname mor.realtimedata.ai through the existing named Cloudflare tunnel (from the ask).
- **C02** Nothing about Matt's operation is assumed: the yard position, the notification address and the dispatcher phone are configuration he supplies; features that need them stay off until set (NEVER ASSUME rule).
- **C03** Every pin post is idempotent (same fix, same content, one row) and a job survives a lost connection or a retried send (architecture rule 1).
- **C04** Caller pages are per-job tokens; the dispatcher side and photos are behind a bearer token; nothing public lists jobs or people (architecture rule 6).

## Evidence per requirement


### P01. The location reaches Matt as the caller's phone's own fix, not as a street address, a description or a hand-dropped pin: callers describe the wrong place, pins land hundreds of yards to a mile off, and his own request form asks for a postal address of a vehicle in the desert.

Evidence: 8 matches in 8 videos. Satisfied by: GET /locate/{token} captures navigator.geolocation; POST /api/pins; test_p01.

- "take I don't know 35 seconds and learn how to drop a pin you hold your finger on a map that's all you do just touch a" [It’s Almost Like They Didn’t Want To Be Rescued (2024-05-03)](https://www.youtube.com/watch?v=6zVYnWJfffI&t=316s)
- "of people out here today they sent me a bad pen the pin they gave me put them like right out here in the campground I" [Mud Pits Sink 35,000 Pound Rig - How Many Vehicles Will It T (2022-10-12)](https://www.youtube.com/watch?v=RrUssCyDXFA&t=589s)
- "head over there and see if we can find them they're struggling to send us a pin so we've just gotta go over there and" [Dodge Charger & Off Roading...What Could Go Wrong? (2022-11-09)](https://www.youtube.com/watch?v=pOmLQ4e99EA&t=208s)
- "for us so i have a feeling that they pin the pin they sent us is not exactly where the car is so we're going to kind" [Lake Mead Drought Makes Havoc For Off Road Trucks! Smells Li (2022-08-05)](https://www.youtube.com/watch?v=mcg8N4mtk7g&t=194s)

### P02. Every fix is stored with its accuracy radius and time; later fixes form a trail; a fix older than fifteen minutes is shown as last known, not as current.

Evidence: 103 matches in 93 videos. Satisfied by: pin.accuracy_m, pin.fixed_at, trail, latest.last_known; test_p02.

- ">> How long has he been collecting these? >> We're dropping this Jimmy off here. This is where Robbie wants it cuz he lacks" [I Can't Believe The Off-Road 6x6 Is Finally Back! (2025-12-14)](https://www.youtube.com/watch?v=2YZUq7mkikg&t=107s)
- ">> I don't know how to get there first. >> Both of these trucks spin hard off the line. If you can feather it right at the" [Racing Ford Rangers at Utah Motorsport Campus (2026-06-29)](https://www.youtube.com/watch?v=XjogmpHpAQ8&t=4410s)
- "putting all that pressure on your buffer coming backwards and ripping it off well we're just gonna go slowly forward we're" [Honda CRV Max Flex!! (2020-05-29)](https://www.youtube.com/watch?v=_Z0LI6qn-fg&t=63s)
- "and you're just going to have to give it a little more Tire spin to clean off the Rocks before you climb up them it looks" [Day #2 Live At The Off-Road Games... Don't Miss Out On The A (2024-03-15)](https://www.youtube.com/watch?v=_cg1nThBANM&t=2219s)

### P03. The first fix goes out the moment the page has it, before any typing, and the page keeps sending while it stays open, because signal is lost in the places people get stuck.

Evidence: 10 matches in 10 videos. Satisfied by: locate page auto-send on first fix + watchPosition; test_p03.

- "and I slid down about 20 ft to where where it's at right now. I came to my senses and, "Oh man, I'm upside down. Holy cow." So, I crawled out and checked my phone for signal and no signal. I had a gash on my head, so the" [I Can't Believe... No One In California Would Rescue Them! (2026-03-08)](https://www.youtube.com/watch?v=ZUCvtnxux8U&t=342s)
- "bottom they weren't able to send me a pin they didn't have good enough service and they weren't sure exactly where they" [I Can't Keep Doing This...Toyota Prius Off Roading Again! (2024-05-01)](https://www.youtube.com/watch?v=aZx7nEIY7U4&t=413s)
- "at the Grand Canyon with nowhere to go there is not good cell reception out here there's not a lot of water out here" [Wild Winter Sends Toyota Tacoma Hanging Off The Edge! (2023-03-24)](https://www.youtube.com/watch?v=4zY0yBCeZ2I&t=207s)
- "they'll be like winter they'll get you because there's no signal here so we didn't have anyone to call it except for" [The Infamous Lava Point TRAP Claims Its First Winter Victim (2020-12-18)](https://www.youtube.com/watch?v=Ny_T28lCpf0&t=330s)

### P04. When the phone gives no fix, the caller can describe where they are and read their coordinates aloud, and the job still exists.

Evidence: 4 matches in 4 videos. Satisfied by: described_location, coordinates read-out, 422 only when both are missing; test_p04.

- "headed up there to see if we can get him out. They gave us some GPS coordinates which I believe are good. So, we should" [You Took Your Prius WHERE?!! (2020-02-07)](https://www.youtube.com/watch?v=Rl2t1AkTC98&t=18s)
- "they're already down there they sent me a text said they're down there waiting for us so i have a feeling that they pin" [Lake Mead Drought Makes Havoc For Off Road Trucks! Smells Li (2022-08-05)](https://www.youtube.com/watch?v=mcg8N4mtk7g&t=190s)
- "they didn't say they were on the road they said they're up by the construction they didn't say they crashed into the" [So...College Kids in a Ford Super Duty Made a Call (2020-10-28)](https://www.youtube.com/watch?v=kIA6Id9SErs&t=767s)
- "all right we just turned on the lava point road they said they were at the campground but they" [Did I Set My Team Up For Failure? (2022-08-17)](https://www.youtube.com/watch?v=JSVIRWk3dhY&t=29s)

### P05. Pictures of the situation travel with the pin, up to three per send, the way his own form asks for three; the picture is how he judges the job before driving.

Evidence: 40 matches in 39 videos. Satisfied by: up to 3 photos per POST, magic-byte checked, 8 MB each; test_p05.

- "for a side by side that's stuck out here in San Hollow they sent me some pictures looks like the rear bolts that hold the" [What Happened Here?! (2024-04-24)](https://www.youtube.com/watch?v=ENSH08pouzQ&t=339s)
- "he says I've got a couple bad ideas I've taken a couple of pictures and I've gave him my input on what I don't like but I" [Is This A Sabotage For The Off Road Wrecker Games?! (2023-02-05)](https://www.youtube.com/watch?v=QDXoXmZnVXg&t=248s)
- "see if we can get them figured out he he sent me some pictures and he's crossed up pretty bad and he's blocking the road" [Trouble On CRY BABY! This Is Steep!!￼ (2019-09-13)](https://www.youtube.com/watch?v=ca4mmxTjzz4&t=22s)
- "pick up the wagon. They said it's done. Sent me some pictures. Looks good. and it's been like a month since the first" [Full Build: 1960's Corvair Built Into Greatest Off-Road Vehi (2025-07-30)](https://www.youtube.com/watch?v=_1oWrmMwwBA&t=6631s)

### P06. The caller states the vehicle (year, make, model), its drivetrain, and whether four-wheel drive actually works; the job is planned from that.

Evidence: 488 matches in 322 videos. Satisfied by: fields vehicle, drivetrain, fwd_works; test_p06.

- "quite a bit matt you need to start taking care of yourself." It's because bedtime can come at any time but work always comes in the morning so we got a call for a Chevy that is broken down on the Arizona strip and we are" [Overlander Gets Way Over His Head... Stay Out Of Elbow Canyo (2025-06-27)](https://www.youtube.com/watch?v=8YytmJtxiNY&t=714s)
- "Well, it's the next day and we've been driving for how long? 7 hours. Yeah. All right. And we got a call for a Jeep that is stuck. It's precariously perched. Like it slid over. It's on the edge of a cliff. The customer w" [I Can't Believe... No One In California Would Rescue Them! (2026-03-08)](https://www.youtube.com/watch?v=ZUCvtnxux8U&t=2731s)
- ">> Colin, are you still in two wheel drive? >> Yeah, we've been in two wheel drive this whole time. I didn't want to lock in the" [Novice Makes An Expensive Mistake! (2025-10-08)](https://www.youtube.com/watch?v=pLSnBLj_Zr8&t=729s)
- "there is no more for you man you're on a road so we got a call for a jeep that is precariously perched on a precipice that" [The WORST Place To Get Stuck Ever! Driving On Cliffs Edge (2023-02-17)](https://www.youtube.com/watch?v=KvuJc59A7P4&t=2s)

### P07. The caller states what the vehicle is in and how it sits: sand, mud, snow, water, rocks, a wash, high-centered, rolled, off the edge.

Evidence: 1028 matches in 564 videos. Satisfied by: field stuck_in with the corpus's own categories; test_p07.

- "all right but well it came up here so I've got a lot of faith that it's going to go down all right so there's a piece of metal hanging down it's catching rocks every once in a while so we're going to check it out see wha" [Overlander Gets Way Over His Head... Stay Out Of Elbow Canyo (2025-06-27)](https://www.youtube.com/watch?v=8YytmJtxiNY&t=504s)
- "it under the seat, but another valuable asset right there. So, I gave Colin instructions to hook up to something so that when the truck rolls over that it's not, you know, they're not buried and inaccessible or pinched o" [I Can't Believe... No One In California Would Rescue Them! (2026-03-08)](https://www.youtube.com/watch?v=ZUCvtnxux8U&t=411s)
- ">> So, we got a call for a vehicle that has plummeted off a cliff and is now a pile of carnage at the bottom of a very steep" [Toyota Launches 1,000 Feet Over A Cliff! (2025-11-23)](https://www.youtube.com/watch?v=R1f1h8Q8UOU&t=8s)
- "a chevy tahoe i believe that's pulling a camp trailer that is stuck in the mud up here on the sheep's bridge road so we're" [Oh No! Chevy Tahoe And A Trailer Stuck In Deep Mud (2021-04-23)](https://www.youtube.com/watch?v=1fA6l_F8Ylc&t=7s)

### P08. The caller states whether the vehicle runs and can move under its own power, because a tow and a pull are different jobs.

Evidence: 235 matches in 167 videos. Satisfied by: field runs; test_p08.

- "at that this is a serious piece of iron look at these wheels that's intense you stood on a platform like so uh-huh and as it's running you control the board like this oh and it' move your your blade move the blade up and" [Overlander Gets Way Over His Head... Stay Out Of Elbow Canyo (2025-06-27)](https://www.youtube.com/watch?v=8YytmJtxiNY&t=786s)
- ">> So, we got a call for a Jeep that rolled over and now it won't start and has no brakes. So, we're going to go pick it up" [He Rolled His Jeep… The Brakes Don’t Work! (2026-02-04)](https://www.youtube.com/watch?v=aMp72vSNvJk&t=5s)
- "broke off or anything. It's just It just won't start. Won't run. So, we've got to figure out if we're pulling it out or if" [Ford Bronco Leaves Family of 4 STRANDED In The Desert! (2026-04-10)](https://www.youtube.com/watch?v=OKJSX3HfvRs&t=65s)
- "you even built the drive actually yet no but no no brakes but it will have brakes on it so don't you worry none about that" [Did We Make The Bombi Too Powerful? Massive LS Engine Barely (2023-08-06)](https://www.youtube.com/watch?v=U60P2RVS_7M&t=158s)

### P09. The caller states how far they are from pavement and which road or trail they came in on, because the way in decides which truck goes.

Evidence: 103 matches in 90 videos. Satisfied by: fields distance_from_pavement, road_in; test_p09.

- "got the tools all packed away now we've got to get this rig turned around and then we got to just tiptoe on out of here so I was mistaken i thought that he came in from the top cuz that's usually what happens or that's w" [Overlander Gets Way Over His Head... Stay Out Of Elbow Canyo (2025-06-27)](https://www.youtube.com/watch?v=8YytmJtxiNY&t=392s)
- "going to take the slack out of this and we're going to move everybody into space together. So, this job that we're doing right now actually came in on our more rescue page. So, if you know of a truck that rolled over and" [I Can't Believe... No One In California Would Rescue Them! (2026-03-08)](https://www.youtube.com/watch?v=ZUCvtnxux8U&t=1552s)
- "another job came in on Tom's day off and then a job came in on your day on but we had 11 people and so I got in the back I" [What Did I Do To The Bombi?! (2024-03-03)](https://www.youtube.com/watch?v=EzDWmzrAJQQ&t=1446s)
- "it rolled down into but I'm surprised it is in this good a shape for how far down away it must have rolled multiple times" [Flooded By The Sewer...Nasty Chevy Recovery! (2023-01-25)](https://www.youtube.com/watch?v=r5zcK6LSuiI&t=785s)

### P10. The caller states who is with the vehicle (how many, children, elderly), whether they have water and shade or heat, and how long they have been there, so the dispatcher can judge urgency.

Evidence: 366 matches in 247 videos. Satisfied by: fields people, children, water, exposure, stuck_since; test_p10.

- "skim boarding wake boarding what do they call it snowboarding water boarding we're going to do snowboarding i don't know what it's called but you have a board and you have water and you stand on the board and you skim ac" [I've Waited FOREVER For This... A Dream Come True! (2025-06-29)](https://www.youtube.com/watch?v=tL2h3SPWkiY&t=127s)
- ">> That's why you build a brand is cuz then there's kids like us that remember this. >> So, you've been watching this guy since" [This Mistake Cost Me Over $20,000! (2025-08-31)](https://www.youtube.com/watch?v=73U7nTzLgzM&t=663s)
- ">> I'll take a ride. Yeah, I was about to say I don't want you to get too hot out there. You got to run a little ways. Hop" [Jeep Rescue on a Trail That Won’t Be Here Next Year... (2025-08-06)](https://www.youtube.com/watch?v=DSa3zpvNi3c&t=473s)
- ">> Okay. How did you do this over here? It was too wide, so it was getting too hot. So I kept blowing through. So I slowed" [Full Build: 1960's Corvair Built Into Greatest Off-Road Vehi (2025-07-30)](https://www.youtube.com/watch?v=_1oWrmMwwBA&t=730s)

### P11. The caller states whether there is a trailer or load and whether someone stays with the vehicle and where the keys are.

Evidence: 69 matches in 60 videos. Satisfied by: fields trailer, attended, keys; test_p11.

- "Okay. Are you ready to get in it? I'm ready. Let's do it. We got to take Man. Man, he looked tiny down there. Okay. Yeah. Keys are in it. I don't I don't know if you can hold that cuz I'm going to need to use it for leve" [This Made Me Really Nervous... I Can't Believe It! (2025-12-03)](https://www.youtube.com/watch?v=4jPPKh88QlM&t=159s)
- ">> The The hope that I have is they don't know where the keys are. Is it the keys are in here? The in her panic, she left" [I Never Thought This Was Possible... Our Weirdest Rescues Ye (2026-06-26)](https://www.youtube.com/watch?v=EnsSPjErvLo&t=1151s)
- "trailer and I got a truck and then bring my truck up here with a trailer and get it all right Red's going to tell me back" [This Jeep Needs More Than A Rescue! (2024-05-22)](https://www.youtube.com/watch?v=ozCaPAJebRw&t=245s)
- "That is a stuck truck. So, we got a call for an F-150 that's stuck with a trailer on it, and it's after hours. So, I got" [One Wrong Turn Left Them Stranded All Night Long! (2026-05-27)](https://www.youtube.com/watch?v=9Orzu1uRGqM&t=3s)

### P12. The caller states what they already tried, because digging, jacking and wheel-spinning change what gear is needed and how deep it now is.

Evidence: 77 matches in 69 videos. Satisfied by: field tried; test_p12.

- "how stuck those are. Right. But what makes you think I can pull that sideways enough? Well, unless you spin your wheels. I'm going to be spinning wheels. Let's spin it and pull it out of that and then let's get it moved " [This Mistake Happens TOO MUCH… It’s Getting Out of Hand! (2025-11-19)](https://www.youtube.com/watch?v=FFviCmxVR4o&t=111s)
- "I like to call that wild gold. I'm going to go deeper. Okay. Okay. Got I got to get to the bottom of that hole with what you're digging out. Do you mind if I take a little bit and just practice? Don't look up. Sweet." [I Can't Believe... No One In California Would Rescue Them! (2026-03-08)](https://www.youtube.com/watch?v=ZUCvtnxux8U&t=896s)
- "tried to back up got more stuck and that didn't work and then he kept doing it till the vehicle was overheated and died" [The Reason Jeeps Aren’t Good At Recovery (2024-08-16)](https://www.youtube.com/watch?v=CTOequ4JTLY&t=494s)
- "it in places and I think that's what he did as he tried to drive through a snow drift so we'll see it's all speculation" [I Can’t Stand This… The Off-Road 6x6 Is Killing Me! (2025-01-26)](https://www.youtube.com/watch?v=nvqJh5JYvs0&t=1761s)

### P13. The person on the phone is often not the person with the vehicle: the link can be forwarded and each pin records who set it.

Evidence: 6 matches in 5 videos. Satisfied by: reported_by self|relay, forward instruction on the page; test_p13.

- "just touched them on the map um cuz he was listening to what his wife said and where she thought it was. So, I I don't" [I Never Thought This Was Possible... Our Weirdest Rescues Ye (2026-06-26)](https://www.youtube.com/watch?v=EnsSPjErvLo&t=657s)
- "just touched them on the map um cuz he was listening to what his wife said and where she thought it was. So, I I don't" [Wife Missing For 48 Hours In Las Vegas Desert! (2025-07-13)](https://www.youtube.com/watch?v=WN3qAf1CVhU&t=363s)
- "tried contacting them a dozen times over that period and finally the mom called me back because I texted a picture of" [***Runaway Rzr Story*** (2019-07-15)](https://www.youtube.com/watch?v=kr244SOV1i0&t=132s)
- "the map um cuz he was listening to what his wife said and where she thought it was. So, I I don't think they're" [This Is IMPOSSIBLE They Claimed! (2025-12-21)](https://www.youtube.com/watch?v=KLfnhXyIDn8&t=3426s)

### P14. Sending the link is one tap for the dispatcher: the text is prefilled and opens the phone's messaging app, replacing the typed 'this is Matt please send me your location and a picture of the situation'.

Evidence: 40 matches in 39 videos. Satisfied by: POST /api/intake returns text + sms: deep link; dispatch page one-tap; test_p14.

- "now. That doesn't feel great in there. I think the pressure of this is Matt's vehicle feels worse than the actual spot" [Live At The Off-Road Games... Don't Miss Out On The Action (2025-03-20)](https://www.youtube.com/watch?v=JqyFWxVoTm8&t=10165s)
- "and ask him some questions about this car hello this is Matt I think I've been messaging you about a 61 Lakewood wagon" [Huge Military Axles & A New Corvair...What Should I Build Ne (2023-05-21)](https://www.youtube.com/watch?v=qWxX5f8gYro&t=48s)
- "head over there and see if we can find them they're struggling to send us a pin so we've just gotta go over there and" [Dodge Charger & Off Roading...What Could Go Wrong? (2022-11-09)](https://www.youtube.com/watch?v=pOmLQ4e99EA&t=208s)
- "that picture you sent me I haven't seen it so just send me your location and that way I can drive straight to you so" [Mud Pits Sink 35,000 Pound Rig - How Many Vehicles Will It T (2022-10-12)](https://www.youtube.com/watch?v=RrUssCyDXFA&t=164s)

### P15. What the caller sends reaches Matt as one job card: on the dispatch page live, by email the moment a pin lands when an address is configured, and as a one-tap text for the driver with the navigation link, because the operator drives to the pin.

Evidence: 13 matches in 12 videos. Satisfied by: GET /dispatch, email notification, GET /api/pins/{token}/summary; test_p15.

- "going to take the slack out of this and we're going to move everybody into space together. So, this job that we're doing right now actually came in on our more rescue page. So, if you know of a truck that rolled over and" [I Can't Believe... No One In California Would Rescue Them! (2026-03-08)](https://www.youtube.com/watch?v=ZUCvtnxux8U&t=1552s)
- "so call it the guy he was able to drop a pin so we're gonna drive straight to him got a little bit of a drive we'll be" [Toyota Helplessly Stuck On The Meadow (2019-06-22)](https://www.youtube.com/watch?v=J8hU7OVsrLg&t=15s)
- "on your right oh arrived we've arrived so we've arrived at the pin that the customer gave us that said I turned on" [This Will Be The HARDEST Rescue Ever... (2024-03-22)](https://www.youtube.com/watch?v=CFx9JMO7wm8&t=217s)
- "and we're getting bounced all over the place GPS says we'll be there in an hour and 15 minutes it's probably right" [Forced To Use Equipment I Despise Out On The Arizona Strip. (2023-06-16)](https://www.youtube.com/watch?v=EWSVYD7iU8k&t=397s)

### P16. The caller leaves a callback number and consents to texts, the two things his existing form already requires.

Evidence: 55 matches in 46 videos. Satisfied by: fields callback, sms_consent; test_p16.

- "say in the right context. So, I'm going to try to put something in context here. When you're on trails like this, I don't" [These Kids Pushed It Too Far… And Paid The Price! (2025-09-24)](https://www.youtube.com/watch?v=TH_C-_Toi80&t=550s)
- "communicating with him he had an app on his phone where he could just read what we were saying super cool guys from Ohio" [Ford F350 Saved By Jeep. (2019-06-24)](https://www.youtube.com/watch?v=LKcor-wWaAU&t=385s)
- "bottoming it out and binding up, usually if you can get a hold of them, you can get them out with some pliers. So that's" [This Isn't Working...My Fleet Is Wounded! (2026-03-01)](https://www.youtube.com/watch?v=T8_oI1Kn43E&t=1569s)
- "we always forget shirts with a snow cap all right you're gonna have to text me your mailing address and your shirt size" [This Looks Like A Job For The Snow Cat! (2021-12-31)](https://www.youtube.com/watch?v=bPYaobzRRAI&t=767s)
