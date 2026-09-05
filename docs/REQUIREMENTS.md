# Map requirements, grounded in the corpus

Generated 2026-09-05T22:40:59+02:00 by `pipeline/requirements.py`. A requirement is admitted only with evidence from the `matts_off_road_recovery` tenant; counts are of quote-verified events, titles and transcript matches in recovery-job videos (860). Every example links to its second.

| id | kind | requirement | evidence | videos | satisfied by |
|---|---|---|---|---|---|
| R01 | map | Show the places where recoveries recur, with how many jobs each place produced and when. | 17 | 16 | GET /api/places; map markers sized by job count; test_r01 |
| R02 | map | Every place and every job on the map links to the video at the second the evidence was spoken. | 1290 | 626 | quote_url on every job and place record; test_r02 |
| R03 | data | Record the surface each job was stuck in (sand, mud, snow, ice, water, rock, dirt) and show the mix per place. | 146 | 126 | job.surface enum; place surface histogram; test_r03 |
| R04 | data | Show seasonality: which months each place produces jobs, so a reader sees snow, flood and heat seasons. | 189 | 150 | place month histogram from upload dates; test_r04 |
| R05 | data | Record the vehicle class and drivetrain of each job (car, SUV, pickup, Jeep, side-by-side, van or RV, EV; 2WD, 4WD, AWD; rental), and show what gets stuck where. | 61 | 55 | job.vehicle fields; place vehicle histogram; test_r05 |
| R06 | data | Tag the cause of each job where the speech names one: navigation app, weather, vehicle capability, driver decision, mechanical failure, water crossing. | 230 | 186 | job.causes list; filter by cause; test_r06 |
| R07 | data | Name trap roads and turns, and keep the road's local name beside the map name, because they differ. | 122 | 81 | place.aliases and place.known_as; test_r07 |
| R08 | intake | Replace the text 'please send me your location and a picture of the situation' with a link that captures the caller's position itself. | 10 | 10 | GET /locate/{token} page; POST /api/pins; test_r08 |
| R09 | intake | Store the fix's accuracy radius and timestamp with every pin, and show both to the dispatcher, because customer pins are off by hundreds of yards or a mile. | 8 | 7 | pin.accuracy_m, pin.fixed_at; dispatcher shows radius circle; test_r09 |
| R10 | intake | When the phone has no signal or cannot get a fix, keep the last known fix with its time, show the caller their own coordinates to read aloud, and accept a described location instead of failing silently. | 9 | 9 | locate page offline state; pin.last_known flag; coordinates read-out; test_r10 |
| R11 | intake | Capture a photo of the situation with the pin; the photo is how the operator judges the job before driving. | 33 | 32 | locate page photo upload; pin.photo; test_r11 |
| R12 | intake | Ask the caller for the vehicle, its drivetrain and what it is stuck in, because the job is planned from that. | 6 | 6 | locate page vehicle fields; pin.vehicle, pin.stuck_in; test_r12 |
| R13 | dispatch | Give the dispatcher a map of open pins with distance from base and a one-tap open-in-navigation link; the operator drives to the pin. | 12 | 11 | GET /dispatch; navigation links; distance; test_r13 |
| R14 | intake | Support a relay caller: the person on the phone is often not the person who is stuck, so the link can be forwarded and the pin records who set it. | 6 | 5 | pin.reported_by (self | relay); forwardable token; test_r14 |
| R15 | map | The hotspot map is public, the way the channel already warns tourists; intake and dispatch views are gated per job. | 6 | 6 | public /, gated /dispatch and /locate/{token}; test_r15 |
| R16 | map | Filter and search the map by place, surface, vehicle class, cause and year. | 2932 | 759 | client-side filters over /api/jobs; test_r16 |

## Constraints from the ask and the engineering rules (not from the corpus)

- **C01** Persistent public hostname mor.realtimedata.ai through the existing named Cloudflare tunnel (from the ask).
- **C02** Never place a point the corpus cannot justify: a place with no geocode is listed as ungeocoded, never guessed (NEVER ASSUME rule).
- **C03** Idempotent rebuild from the archive; new uploads flow harvest -> extraction -> map with no manual step (architecture rule 1 and 7).
- **C04** Public map has no secrets or PII; intake pins live behind per-job tokens; dispatcher view behind a token (architecture rule 6).

## Evidence per requirement


### R01. Show the places where recoveries recur, with how many jobs each place produced and when.

Evidence: 17 matches in 16 videos. Satisfied by: GET /api/places; map markers sized by job count; test_r01.

- "there's a a lot of people when you show up to rescue they don't wave at you so you don't know they're the ones that you're helping" [ANY Jeep Can Get Stuck Here... (2024-07-12)](https://www.youtube.com/watch?v=lYOkiwYCTns&t=920s)
- "I think we're lost what do you think Tom I think we're lost too we're gonna turn around here again see if we can find them" [Extreme Recovery Putting My Life At Risk! (2023-06-30)](https://www.youtube.com/watch?v=TBLieGA_P3Q&t=245s)
- "I've been out here all the time. I have never been to the Flintstone house. I've never been to those places." [Matt’s Off-Road Games: The Greatest Wreckers Battle for the  (2026-03-20)](https://www.youtube.com/watch?v=8Tlu7N-NE9U&t=1922s)
- "they sent me a pin again and it's just behind us on the main road I bet they're off a little drop" [I Left My Wife Jaymie... Rescues Don't Get Harder Than This! (2023-06-07)](https://www.youtube.com/watch?v=dqe508OSU5M&t=363s)

### R02. Every place and every job on the map links to the video at the second the evidence was spoken.

Evidence: 1290 matches in 626 videos. Satisfied by: quote_url on every job and place record; test_r02.

- "I don't see him out there do you no but he could be back over there he was pretty close to the road there we passed him by now I think yeah or is he over here oh he's right there he's right at the very end there he is" [I Expected More From This GMC.... (2024-09-11)](https://www.youtube.com/watch?v=IgR2395Gac0&t=66s)
- "I hope this guy's down here well there's a guy right there I'm hoping it's him all right is this him right here this is him right here good job your tracking skills brought us right in on him" [Maybe We Should Leave This To The Professionals. (2023-05-10)](https://www.youtube.com/watch?v=LH2mB7pMWAU&t=834s)
- "we're definitely on their Trail there's only one set of tire tracks and they happen to be patagonias and they're heading down this Trail so fingers crossed we're almost to them" [The Sand Trap Is The Worst Place Ever! (2023-08-04)](https://www.youtube.com/watch?v=YrrcTmMfqA4&t=348s)
- "Man, it it got too dark for the drone. So, I don't know what this looks like, but >> it so far winch lines are still coming in and there's still a lot of weight along them." [Toyota Launches 1,000 Feet Over A Cliff! (2025-11-23)](https://www.youtube.com/watch?v=R1f1h8Q8UOU&t=4696s)

### R03. Record the surface each job was stuck in (sand, mud, snow, ice, water, rock, dirt) and show the mix per place.

Evidence: 146 matches in 126 videos. Satisfied by: job.surface enum; place surface histogram; test_r03.

- "the roads are in pretty rough shape well this is just like a power line road it's a check on power lines and it's muddy and snowy and icy not designed necessarily for a fulls sizee truck and trailer" [It’s All My Fault! My Ford Super Duty Needs A Rescue! (2022-02-18)](https://www.youtube.com/watch?v=khwfdqA33uQ&t=63s)
- "they are in a weird spot that's not what I was expecting yeah dude we got to pull them back like 50 ft it does get pretty soft for pretty quick right here" [How Did You Get Your Jeep Here?! (2024-06-28)](https://www.youtube.com/watch?v=6c3JDASqtdw&t=948s)
- "This sand is super soft. Instead of trying to pull him back out to where he can drive out, we are just going to pull him all the way back to the pavement." [I Do NOT Understand How This Happened? New Truck Breaks Axle (2026-07-15)](https://www.youtube.com/watch?v=dM60AyHZ3Kg&t=734s)
- "when we were digging it out earlier like once you get down far enough it's pretty hard but then like as soon as the truck moves it just like goes soft" [Lake Powell Drought Makes Havoc For Off Road Trucks! (2022-07-08)](https://www.youtube.com/watch?v=UBsTIkPZoB0&t=616s)

### R04. Show seasonality: which months each place produces jobs, so a reader sees snow, flood and heat seasons.

Evidence: 189 matches in 150 videos. Satisfied by: place month histogram from upload dates; test_r04.

- "the temperature changes a lot over the course of a day it can and does typically here so you can drive in on stuff like this in the morning when it's just really cold and really crispy and then later in the day when it warms up it gets really slick" [I Didn’t Know This Would Be Impossible (2022-12-30)](https://www.youtube.com/watch?v=IR5wz85XqdM&t=408s)
- "Jamie I'm a little worried that your weather report isn't going to be accurate for the top of the mountain it probably won't be it's probably going to be a little cooler up there" [What's Going On, Snow Recoveries In June?! (2023-06-09)](https://www.youtube.com/watch?v=a1fpr_qsTtQ&t=89s)
- "he said that they tried to put the helicopter up to come help us look, but there's a weather cell coming through that's not good for flying in." [Wife Missing For 48 Hours In Las Vegas Desert! (2025-07-13)](https://www.youtube.com/watch?v=WN3qAf1CVhU&t=573s)
- "It looks like there will be nothing but snow for the next two weeks, but for the jeeps to stop, there needs to be more than a foot of snow." [Major Mistakes were Made, Failed Rescue! (2021-02-19)](https://www.youtube.com/watch?v=x250sUg9RAg&t=151s)

### R05. Record the vehicle class and drivetrain of each job (car, SUV, pickup, Jeep, side-by-side, van or RV, EV; 2WD, 4WD, AWD; rental), and show what gets stuck where.

Evidence: 61 matches in 55 videos. Satisfied by: job.vehicle fields; place vehicle histogram; test_r05.

- "this thing was stuck though sitting on top of that hill at an angle with the two wheel drive with the wheels you know all the weight off of it of course it got stuck" [That Was A Good Effort.... Just Wasn't Enough! (2024-08-23)](https://www.youtube.com/watch?v=5ECl9TebbgI&t=442s)
- "this is a very stock rig it is a Rubicon which is helping immensely with its capabilities but man it sure would be nice to have some 35s or 37s on it" [This Will Be The HARDEST Rescue Ever... (2024-03-22)](https://www.youtube.com/watch?v=CFx9JMO7wm8&t=1090s)
- "Hopefully the Toyota shot through it. We're going to make it through that. I'm going to unhook, and then this car can drive down to the main road." [How Is This Not Tipping Over?! (Moving Truck Hangs Over The  (2026-04-17)](https://www.youtube.com/watch?v=X1riP1fF6I4&t=1027s)
- "it was surprisingly hard tell me about that man is it just the two-wheel drive or the super soft sand that was a pretty hard pull" [Extreme Heat Conditions Make For Tough Recoveries! (2023-08-09)](https://www.youtube.com/watch?v=D46E1Dm0m_I&t=1199s)

### R06. Tag the cause of each job where the speech names one: navigation app, weather, vehicle capability, driver decision, mechanical failure, water crossing.

Evidence: 230 matches in 186 videos. Satisfied by: job.causes list; filter by cause; test_r06.

- "something's broken I get I'm locked up I'm going to let off the brakes a little see if I roll oh yes can you steer this thing no look it's like hitting locked something's locked" [Nerve Wracking Recovery… Bronco Lost Steering (2024-04-19)](https://www.youtube.com/watch?v=OvDpoEUapdw&t=662s)
- "I started slipping in the snow , and I did n't understand why. After it got stuck , I put the tow straps underneath and saw that the front axle was broken ." [Major Mistakes were Made, Failed Rescue! (2021-02-19)](https://www.youtube.com/watch?v=x250sUg9RAg&t=170s)
- "is the four-wheel drive not working it's not four-wheel drive it's just a two wheel drive a two all right big truck two whe Drive kind of don't make sense" [That Was A Good Effort.... Just Wasn't Enough! (2024-08-23)](https://www.youtube.com/watch?v=5ECl9TebbgI&t=198s)
- "they were saying that he broke a drive shaft, but that's not what happened. What happened was the the axle flexed so far away it pulled the splines out" [Matt’s Off-Road Games: The Greatest Wreckers Battle for the  (2026-03-20)](https://www.youtube.com/watch?v=8Tlu7N-NE9U&t=1519s)

### R07. Name trap roads and turns, and keep the road's local name beside the map name, because they differ.

Evidence: 122 matches in 81 videos. Satisfied by: place.aliases and place.known_as; test_r07.

- "you look encore eating stuck in the sand down a babylon mill so they were able to drop us a pin and they are right down by" [F150 Rollover! Broken Honda Pilot! Buick Stuck! (2019-06-26)](https://www.youtube.com/watch?v=Wv3LQ5JCI7o&t=372s)
- "Toyota that is stuck in the sand down by the river at Babylon Mills we're heading down there into morver to get it out got" [Golden Nugget Doesn't Want To Run! (2023-08-30)](https://www.youtube.com/watch?v=_id6-AhM_Sg&t=6s)
- "a rental RV that stuck out a SAN hollow they took a wrong turn and they tried to turn around and they got their wheels in" [Motorhomes, M&M's, and a mystery announcement! (2020-03-12)](https://www.youtube.com/watch?v=RcJDrBJc4nE&t=4s)
- "Looks like you could use a little help. a wrong turn coming out this way to main road right there and it just kept going" [It Really Happened, I Got The Morrvair Stuck!!! (2021-08-20)](https://www.youtube.com/watch?v=ZlnQ-rXRziA&t=148s)

### R08. Replace the text 'please send me your location and a picture of the situation' with a link that captures the caller's position itself.

Evidence: 10 matches in 10 videos. Satisfied by: GET /locate/{token} page; POST /api/pins; test_r08.

- "head over there and see if we can find them they're struggling to send us a pin so we've just gotta go over there and" [Dodge Charger & Off Roading...What Could Go Wrong? (2022-11-09)](https://www.youtube.com/watch?v=pOmLQ4e99EA&t=208s)
- "that picture you sent me I haven't seen it so just send me your location and that way I can drive straight to you so" [Mud Pits Sink 35,000 Pound Rig - How Many Vehicles Will It T (2022-10-12)](https://www.youtube.com/watch?v=RrUssCyDXFA&t=164s)
- "Holo peeps all right the customer wasn't able to send us a location so we're actually going to be going on a little" [We Found The Biggest Problem With The Ford Bronco! (2023-12-13)](https://www.youtube.com/watch?v=YDiS8NcTB1c&t=38s)
- "so I send them a text that says this is Matt please send me your location and a picture of the situation when I've" [I Should’ve Listened To All Of You! (2022-09-30)](https://www.youtube.com/watch?v=dZWQk3iUQCk&t=426s)

### R09. Store the fix's accuracy radius and timestamp with every pin, and show both to the dispatcher, because customer pins are off by hundreds of yards or a mile.

Evidence: 8 matches in 7 videos. Satisfied by: pin.accuracy_m, pin.fixed_at; dispatcher shows radius circle; test_r09.

- "of people out here today they sent me a bad pen the pin they gave me put them like right out here in the campground I" [Mud Pits Sink 35,000 Pound Rig - How Many Vehicles Will It T (2022-10-12)](https://www.youtube.com/watch?v=RrUssCyDXFA&t=589s)
- "for us so i have a feeling that they pin the pin they sent us is not exactly where the car is so we're going to kind" [Lake Mead Drought Makes Havoc For Off Road Trucks! Smells Li (2022-08-05)](https://www.youtube.com/watch?v=mcg8N4mtk7g&t=194s)
- "so the customer's pin was not correct they were off by like a mile we drove to the West a little too far so we're" [What Happened Here?! (2024-04-24)](https://www.youtube.com/watch?v=ENSH08pouzQ&t=427s)
- "trailhead we're gonna look up there so the GPS coordinates definitely off she did give me some good information" [Babylon Mill..No Wait..Babylon Arch (2019-06-17)](https://www.youtube.com/watch?v=2JA94EzHSKQ&t=142s)

### R10. When the phone has no signal or cannot get a fix, keep the last known fix with its time, show the caller their own coordinates to read aloud, and accept a described location instead of failing silently.

Evidence: 9 matches in 9 videos. Satisfied by: locate page offline state; pin.last_known flag; coordinates read-out; test_r10.

- "and I slid down about 20 ft to where where it's at right now. I came to my senses and, "Oh man, I'm upside down. Holy cow." So, I crawled out and checked my phone for signal and no signal. I had a gash on my head, so the" [I Can't Believe... No One In California Would Rescue Them! (2026-03-08)](https://www.youtube.com/watch?v=ZUCvtnxux8U&t=342s)
- "bottom they weren't able to send me a pin they didn't have good enough service and they weren't sure exactly where they" [I Can't Keep Doing This...Toyota Prius Off Roading Again! (2024-05-01)](https://www.youtube.com/watch?v=aZx7nEIY7U4&t=413s)
- "take I don't know 35 seconds and learn how to drop a pin you hold your finger on a map that's all you do just touch a" [It’s Almost Like They Didn’t Want To Be Rescued (2024-05-03)](https://www.youtube.com/watch?v=6zVYnWJfffI&t=316s)
- "head over there and see if we can find them they're struggling to send us a pin so we've just gotta go over there and" [Dodge Charger & Off Roading...What Could Go Wrong? (2022-11-09)](https://www.youtube.com/watch?v=pOmLQ4e99EA&t=208s)

### R11. Capture a photo of the situation with the pin; the photo is how the operator judges the job before driving.

Evidence: 33 matches in 32 videos. Satisfied by: locate page photo upload; pin.photo; test_r11.

- "he says I've got a couple bad ideas I've taken a couple of pictures and I've gave him my input on what I don't like but I" [Is This A Sabotage For The Off Road Wrecker Games?! (2023-02-05)](https://www.youtube.com/watch?v=QDXoXmZnVXg&t=248s)
- "All right. I didn't get a good pin from the customer, but they sent me a picture and I recognized that this to be the" [Hardest Cliff Recoveries We've Ever Done! (2025-07-23)](https://www.youtube.com/watch?v=q8oPK3U-U60&t=3118s)
- "is the first job for the heavy record on its native soil from the pictures I don't think it needs the heavy record it" [Why Am I Rescuing A Sports Car Off Road?! (2023-03-15)](https://www.youtube.com/watch?v=sqO4-a8bBYQ&t=68s)
- "the funnel. We do have an exact pin and from the picture that he showed us, it looks correct. So, that's where we're" [Driver Got Lucky... About Going Off the Trail’s Edge! (2025-10-01)](https://www.youtube.com/watch?v=-MCltd-Bif4&t=370s)

### R12. Ask the caller for the vehicle, its drivetrain and what it is stuck in, because the job is planned from that.

Evidence: 6 matches in 6 videos. Satisfied by: locate page vehicle fields; pin.vehicle, pin.stuck_in; test_r12.

- "they said the four-wheel drive is not working so basically a two-wheel drive truck at this point" [Lost, Broken, And Out Of Gas! How Does This Happen? (2022-11-16)](https://www.youtube.com/watch?v=53O336VcBr8&t=159s)
- "Now, they said the four-wheel drive is broken. I'm interested to see if that's the case." [My 12,000 Pound Rig Buried In Snow... What Were You Thinking (2026-01-16)](https://www.youtube.com/watch?v=opPmPBg8PVw&t=634s)
- "he says he might have messed up the transfer case or something oh that's not promising" [Throttle To The Floor, 15,000lbs Rescue at High Speeds! (2021-09-22)](https://www.youtube.com/watch?v=yWnbs516gWk&t=152s)
- "he says his transfer case is broke, so he can't put it in four-wheel drive" [This Is Falling Apart on the Trail... It Has Been Through It (2026-01-14)](https://www.youtube.com/watch?v=4UJTqDjM2C4&t=713s)

### R13. Give the dispatcher a map of open pins with distance from base and a one-tap open-in-navigation link; the operator drives to the pin.

Evidence: 12 matches in 11 videos. Satisfied by: GET /dispatch; navigation links; distance; test_r13.

- "so call it the guy he was able to drop a pin so we're gonna drive straight to him got a little bit of a drive we'll be" [Toyota Helplessly Stuck On The Meadow (2019-06-22)](https://www.youtube.com/watch?v=J8hU7OVsrLg&t=15s)
- "on your right oh arrived we've arrived so we've arrived at the pin that the customer gave us that said I turned on" [This Will Be The HARDEST Rescue Ever... (2024-03-22)](https://www.youtube.com/watch?v=CFx9JMO7wm8&t=217s)
- "and we're getting bounced all over the place GPS says we'll be there in an hour and 15 minutes it's probably right" [Forced To Use Equipment I Despise Out On The Arizona Strip. (2023-06-16)](https://www.youtube.com/watch?v=EWSVYD7iU8k&t=397s)
- "really nice day out here okay we're getting close to where the pin is I think oh I see a white truck over here" [This Isn't The Outback! Subaru Loses To Utah Mud (2024-02-07)](https://www.youtube.com/watch?v=CFxeE2LUe7Y&t=628s)

### R14. Support a relay caller: the person on the phone is often not the person who is stuck, so the link can be forwarded and the pin records who set it.

Evidence: 6 matches in 5 videos. Satisfied by: pin.reported_by (self | relay); forwardable token; test_r14.

- "just touched them on the map um cuz he was listening to what his wife said and where she thought it was. So, I I don't" [I Never Thought This Was Possible... Our Weirdest Rescues Ye (2026-06-26)](https://www.youtube.com/watch?v=EnsSPjErvLo&t=657s)
- "just touched them on the map um cuz he was listening to what his wife said and where she thought it was. So, I I don't" [Wife Missing For 48 Hours In Las Vegas Desert! (2025-07-13)](https://www.youtube.com/watch?v=WN3qAf1CVhU&t=363s)
- "tried contacting them a dozen times over that period and finally the mom called me back because I texted a picture of" [***Runaway Rzr Story*** (2019-07-15)](https://www.youtube.com/watch?v=kr244SOV1i0&t=132s)
- "the map um cuz he was listening to what his wife said and where she thought it was. So, I I don't think they're" [This Is IMPOSSIBLE They Claimed! (2025-12-21)](https://www.youtube.com/watch?v=KLfnhXyIDn8&t=3426s)

### R15. The hotspot map is public, the way the channel already warns tourists; intake and dispatch views are gated per job.

Evidence: 6 matches in 6 videos. Satisfied by: public /, gated /dispatch and /locate/{token}; test_r15.

- "Save Yourself Hours Of Trouble... Everyone Gets Stuck Here!" [Save Yourself Hours Of Trouble... Everyone Gets Stuck Here! (2026-03-25)](https://www.youtube.com/watch?v=wjaptUcXmzI)
- "Parental Warning...Teenagers Bury Jeep Deep In Mud!" [Parental Warning...Teenagers Bury Jeep Deep In Mud! (2023-04-05)](https://www.youtube.com/watch?v=A7xYvCcHMFo)
- "Tourists Beware... Stay Away From Babylon Mills!" [Tourists Beware... Stay Away From Babylon Mills! (2025-03-26)](https://www.youtube.com/watch?v=fdqmfr_87Vw)
- "WARNING: Don't Use This Trail! We Could've Died." [WARNING: Don't Use This Trail! We Could've Died. (2021-09-17)](https://www.youtube.com/watch?v=QUnLRuXRboU)

### R16. Filter and search the map by place, surface, vehicle class, cause and year.

Evidence: 2932 matches in 759 videos. Satisfied by: client-side filters over /api/jobs; test_r16.

- "Out of all the things that this wrecker is really, really, really good at, and there's a lot of them, there are a few things that it's not good at. And one of them is on-road towing, which is literally what I'm doing right now. about 22 miles an hour is where this feels like it's safe and safe to drive." [Ditch Swallows Hummer… Youth Group Stranded in the Desert! (2025-08-22)](https://www.youtube.com/watch?v=vEqE6o5wQNw&t=804s)
- "the temperature changes a lot over the course of a day it can and does typically here so you can drive in on stuff like this in the morning when it's just really cold and really crispy and then later in the day when it warms up it gets really slick" [I Didn’t Know This Would Be Impossible (2022-12-30)](https://www.youtube.com/watch?v=IR5wz85XqdM&t=408s)
- "I am less satisfied at how these are getting lubricated so while these are getting oil pumped and splashed and thrown out towards them these are in are in the center and the oil is actually getting thrown away from them" [Is The Snow Bombi Finally Done?! (2024-05-26)](https://www.youtube.com/watch?v=wuY5Xj26DYY&t=135s)
- "It's been like a whole month since we ran out of gas. There's a video coming up that you guys have probably already watched by the time you see this where we ran out of gas and coasted into the gas station." [I Would've Jumped Out Too, If I Were You! 200ft Backslide (2021-10-15)](https://www.youtube.com/watch?v=vEbtVIFtX-I&t=108s)
