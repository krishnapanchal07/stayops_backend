"""Fictional Gujarati residences and locality-scale positions for Phase 9."""

# City, locality, postal code, latitude, longitude, residence, type, policy, character.
PROPERTIES = (
    ('Ahmedabad', 'Navrangpura', '380009', 23.04, 72.56, 'Kesar Courtyard Residence', 'PG', 'unisex', 'Quiet study hours suit university students, with a shared reading room and evening meals.'),
    ('Ahmedabad', 'Vastrapur', '380015', 23.04, 72.53, 'Mogra Window Living', 'CO_LIVING', 'unisex', 'Flexible single and shared rooms for people working nearby, with an airy common lounge.'),
    ('Ahmedabad', 'Satellite', '380015', 23.03, 72.51, 'Kitewood Student House', 'HOSTEL', 'female', 'Affordable shared rooms, personal wardrobes and a regular housekeeping schedule.'),
    ('Ahmedabad', 'Chandkheda', '382424', 23.11, 72.58, 'Tamarind Step Residency', 'PG', 'male', 'Long-stay shared accommodation with drinking water and a practical laundry area.'),
    ('Gandhinagar', 'Kudasan', '382421', 23.18, 72.64, 'Saffron Veranda House', 'PG', 'unisex', 'A mix of two- and three-sharing rooms for students and commuters, with communal meals.'),
    ('Gandhinagar', 'Sargasan', '382421', 23.19, 72.61, 'Raintree Ledger Living', 'CO_LIVING', 'female', 'Furnished rooms and a relaxed common area for longer stays near office districts.'),
    ('Gandhinagar', 'Infocity', '382009', 23.19, 72.63, 'Nilgiri Nook Residency', 'PG', 'male', 'Study desks and private rooms sit alongside more affordable shared accommodation.'),
    ('Mehsana', 'Radhanpur Road', '384002', 23.60, 72.38, 'Copper Banyan House', 'PG', 'unisex', 'A practical base for trainees and shift workers, with shared laundry and drinking water.'),
    ('Mehsana', 'Modhera Road', '384002', 23.59, 72.37, 'Indigo Gate Residence', 'HOSTEL', 'male', 'Low-cost multi-sharing rooms, individual storage and simple furnished spaces.'),
    ('Rajkot', 'Kalawad Road', '360005', 22.28, 70.77, 'Peepal Lantern Living', 'CO_LIVING', 'unisex', 'Furnished stays near the education corridor, with a lounge for informal study.'),
    ('Rajkot', 'University Road', '360005', 22.29, 70.76, 'Amber Chalk Residence', 'HOSTEL', 'female', 'A student residence with evening quiet hours and a dedicated common study area.'),
    ('Patan', 'University Road', '384265', 23.85, 72.12, 'Stepwell Study House', 'PG', 'unisex', 'Budget beds and single rooms for university students, with desks and evening meals.'),
    ('Vadodara', 'Alkapuri', '390007', 22.31, 73.17, 'Banyan Loom Living', 'CO_LIVING', 'unisex', 'Single rooms and well-furnished shared accommodation for working residents.'),
    ('Vadodara', 'Fatehgunj', '390002', 22.32, 73.19, 'Terracotta Desk Residency', 'PG', 'male', 'Study-friendly shared rooms in a residential neighbourhood with laundry access.'),
    ('Surat', 'Vesu', '395007', 21.16, 72.77, 'Monsoon Wicker House', 'CO_LIVING', 'unisex', 'Common seating and a mix of private and shared rooms for professionals.'),
    ('Surat', 'Adajan', '395009', 21.20, 72.79, 'Tapi Willow Residence', 'PG', 'female', 'Furnished shared rooms, routine housekeeping and an evening quiet period.'),
    ('Anand', 'Vallabh Vidyanagar', '388120', 22.55, 72.93, 'Campus Tamarind House', 'HOSTEL', 'unisex', 'Student rooms with desks and wardrobes, plus a communal dining space.'),
)

FIRST_NAMES = {
    'male': ('Dhruv', 'Harsh', 'Aarav', 'Amit', 'Bhavin', 'Chirag', 'Darshan', 'Dev', 'Harit', 'Jay',
             'Karan', 'Kunal', 'Mihir', 'Neel', 'Nirav', 'Om', 'Parth', 'Rahil', 'Ravi', 'Rohan',
             'Sahil', 'Samir', 'Tapan', 'Uday', 'Ved', 'Yash', 'Zubin'),
    'female': ('Riya', 'Aanya', 'Anvi', 'Asha', 'Avni', 'Bhavya', 'Charvi', 'Devika', 'Diya', 'Esha',
               'Falguni', 'Harini', 'Hetal', 'Isha', 'Janki', 'Kavya', 'Khushi', 'Mansi', 'Meera',
               'Naina', 'Nidhi', 'Palak', 'Pooja', 'Radhika', 'Rashi', 'Sejal', 'Tara', 'Vidhi'),
}
SURNAMES = ('Patel', 'Shah', 'Desai', 'Solanki', 'Parmar', 'Prajapati', 'Joshi', 'Trivedi',
            'Vyas', 'Mehta', 'Pandya', 'Raval', 'Chauhan', 'Barot', 'Dave', 'Gohil', 'Bhatt',
            'Soni', 'Rathod', 'Thakkar', 'Mistry', 'Dalal', 'Panchal', 'Modi', 'Patadia', 'Gandhi')


def person(index, gender):
    names = FIRST_NAMES[gender]
    return names[index % len(names)], SURNAMES[(index // len(names)) % len(SURNAMES)]
