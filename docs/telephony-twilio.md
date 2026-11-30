# Twilio Integration (Optional Alternative)

This guide covers integrating VoiceDesk with Twilio as an alternative to Zadarma. While Zadarma with direct SIP is the primary/recommended path, Twilio is a supported alternative if you already have a Twilio account.

> **Note**: Twilio is an **optional** dependency. Install it with:
> ```bash
> uv sync --extra twilio
> ```

## Architecture with Twilio

```mermaid
sequenceDiagram
    participant Caller
    participant Twilio
    participant ElevenLabs as ElevenLabs SIP
    participant VoiceDesk as VoiceDesk API

    Caller->>Twilio: Dials Twilio number
    Twilio->>ElevenLabs: Routes via Elastic SIP
    ElevenLabs->>VoiceDesk: Tool webhooks
    VoiceDesk-->>ElevenLabs: Responses
    ElevenLabs->>Caller: AI agent speaks
```

## Prerequisites

- **Twilio Account** with a phone number
- **Twilio Elastic SIP Trunking** enabled
- **ElevenLabs Account** with API access
- **VoiceDesk API** deployed and accessible via HTTPS

## Step 1: Configure Twilio Elastic SIP Trunking

### Create a SIP Trunk

1. Log in to [Twilio Console](https://console.twilio.com)
2. Navigate to **Elastic SIP Trunking** → **Trunks**
3. Click **Create new SIP Trunk**
4. Name it (e.g., "VoiceDesk ElevenLabs")

### Configure Origination (Outbound from Twilio)

1. In your SIP Trunk, go to **Origination**
2. Add an Origination URI:
   ```
   sip:sip.rtc.elevenlabs.io:5060;transport=tcp
   ```
3. Set priority to 10, weight to 10
4. Enable the origination URI

### Configure Termination (Inbound to Twilio)

If you need ElevenLabs to make outbound calls through Twilio:

1. Go to **Termination** tab
2. Configure your termination SIP domain
3. Set up authentication (Credential Lists or IP ACL)

### Associate a Phone Number

1. Go to **Phone Numbers** tab in the SIP Trunk
2. Associate your Twilio phone number

## Step 2: Import Number to ElevenLabs

You can use Twilio's native integration or SIP trunk:

### Option A: Native Twilio Integration

```bash
curl -X POST "https://api.elevenlabs.io/v1/convai/phone-numbers" \
  -H "xi-api-key: $ELEVENLABS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "twilio",
    "phone_number": "+14155551234",
    "label": "Twilio VoiceDesk",
    "twilio_account_sid": "ACXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
    "twilio_auth_token": "your-auth-token"
  }'
```

### Option B: SIP Trunk (Recommended)

```bash
curl -X POST "https://api.elevenlabs.io/v1/convai/phone-numbers" \
  -H "xi-api-key: $ELEVENLABS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "sip_trunk",
    "phone_number": "+14155551234",
    "label": "Twilio VoiceDesk",
    "inbound_trunk_config": {
      "media_encryption": "disabled",
      "remote_domains": ["example.pstn.twilio.com"]
    }
  }'
```

## Step 3: Configure TwiML for Routing

If using TwiML instead of Elastic SIP:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Dial>
    <Sip>sip:+14155551234@sip.rtc.elevenlabs.io:5060;transport=tcp</Sip>
  </Dial>
</Response>
```

## Environment Variables

Add to your `.env`:

```bash
# Twilio (optional alternative to Zadarma)
TWILIO_ACCOUNT_SID=ACXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
TWILIO_AUTH_TOKEN=your-auth-token
TWILIO_PHONE_NUMBER=+14155551234
```

## Webhook Signature Validation

When using Twilio webhooks, validate request signatures for security:

```python
from twilio.request_validator import RequestValidator

def validate_twilio_request(request):
    validator = RequestValidator(settings.twilio_auth_token)
    
    # Get the signature from the header
    signature = request.headers.get("X-Twilio-Signature", "")
    
    # Validate
    return validator.validate(
        uri=str(request.url),
        params=dict(request.form),
        signature=signature,
    )
```

> **Note**: VoiceDesk primarily uses ElevenLabs webhooks with HMAC validation.
> Twilio signature validation is only needed if you're receiving direct Twilio
> webhooks (e.g., status callbacks).

## Comparison: Zadarma vs Twilio

| Feature | Zadarma | Twilio |
|---------|---------|--------|
| Setup Complexity | Lower | Higher |
| Cost | Generally lower | Generally higher |
| SIP Trunk Support | Native | Via Elastic SIP |
| Global Coverage | Good | Excellent |
| SDK Required | No | Optional |
| Documentation | Direct ElevenLabs guide | Multiple steps |

## Troubleshooting

### Call not connecting

1. Verify Elastic SIP Trunk is configured correctly
2. Check that the phone number is associated with the trunk
3. Confirm the origination URI points to `sip.rtc.elevenlabs.io`

### One-way audio

1. Check firewall allows UDP for RTP (ports 10000-60000)
2. Verify media encryption settings match between Twilio and ElevenLabs

### Authentication errors

1. For native Twilio integration: verify Account SID and Auth Token
2. For SIP trunk: check credential lists or IP ACL configuration

## Next Steps

- [Configure the VoiceDesk agent](../agent/agent_config.py)
- [Set up webhooks](../app/api/webhooks.py)
- [Primary setup: Zadarma](./telephony-zadarma.md)
