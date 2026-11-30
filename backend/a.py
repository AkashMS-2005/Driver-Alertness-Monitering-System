# 3. Initialize Twilio client
client = Client() 

# Twilio trial accounts require an exact approved template structure
trial_body = "Your Twilio verification code is: 123456"

message = client.messages.create(
    body=trial_body,
    from_=os.environ['TWILIO_PHONE_NUMBER'],
    to='+918618904572' # Replace with your EXACT verified personal phone number (with country code)
)

print(f"✅ Success! Message SID: {message.sid}")
