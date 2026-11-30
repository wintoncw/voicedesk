# Zadarma + ElevenLabs SIP Trunk Setup

This guide walks through connecting a Zadarma virtual phone number to ElevenLabs Agents via SIP trunking. Callers dial your Zadarma number and are routed directly to the ElevenLabs voice AI agent.

## Architecture Overview

```mermaid
sequenceDiagram
    participant Caller
    participant Zadarma as Zadarma PBX
    participant ElevenLabs as ElevenLabs SIP
    participant VoiceDesk as VoiceDesk API

    Caller->>Zadarma: Dials +1-XXX-XXX-XXXX
    Zadarma->>ElevenLabs: SIP INVITE to sip.rtc.elevenlabs.io
    ElevenLabs->>VoiceDesk: Tool webhook (lookup_customer)
    VoiceDesk-->>ElevenLabs: Customer data
    ElevenLabs->>Caller: AI agent speaks
    Note over Caller,ElevenLabs: Conversation continues...
    ElevenLabs->>VoiceDesk: Post-call webhook (transcript)
```

## Prerequisites

- **Zadarma account** with an active virtual phone number
- **ElevenLabs account** with API access (get API key from [Settings](https://elevenlabs.io/app/settings/api-keys))
- **VoiceDesk API** deployed and accessible via HTTPS

## Step 1: Get Your Zadarma Virtual Number

1. Log in to [Zadarma](https://my.zadarma.com/)
2. Go to **Services → Virtual phone numbers**
3. If you don't have a number, purchase one for your desired country
4. Note your number in E.164 format (e.g., `+442079460000`)

## Step 2: Configure Zadarma Cloud PBX

If not already set up, complete the Zadarma PBX quick setup wizard.

### Create a PBX Extension

1. Go to **My PBX → Extensions**
2. Create or select an extension (e.g., `100`)
3. Note the full extension login (e.g., `123456-100`) — you'll need this for outbound calls
4. Generate and save the extension password

### Get Zadarma PBX IP Addresses (Optional)

For IP allowlisting in ElevenLabs, these are Zadarma's PBX signaling IPs:

```
185.45.152.164/32
185.45.152.177/32
185.45.152.200/32
185.45.155.14/32
185.45.155.16/32
195.122.19.20/32
195.122.19.29/32
15.235.128.70/32
31.31.222.201/32
185.45.154.15/32
```

## Step 3: Import Phone Number to ElevenLabs

You can register the SIP trunk phone number via the ElevenLabs dashboard or API.

### Option A: Via ElevenLabs Dashboard

1. Log in to [ElevenLabs](https://elevenlabs.io/)
2. Go to **Conversational AI → Phone Numbers**
3. Click **Import number → From SIP Trunk**
4. Configure:

   | Field | Value |
   |-------|-------|
   | **Label** | `Zadarma VoiceDesk` (or your preferred name) |
   | **Phone Number** | Your number in E.164 format (e.g., `+442079460000`) |

5. **Inbound Configuration:**

   | Field | Value |
   |-------|-------|
   | Media Encryption | `Disabled` (Zadarma uses TCP without SRTP) |
   | Allowed Source IPs | Leave as `0.0.0.0/0` or add Zadarma IPs above |
   | Authentication | Leave empty (not required for inbound) |

6. **Outbound Configuration** (for agent-initiated calls):

   | Field | Value |
   |-------|-------|
   | Address | `pbx.zadarma.com` |
   | Transport Type | `TCP` |
   | Media Encryption | `Disabled` |
   | SIP Trunk Username | Your PBX extension (e.g., `123456-100`) |
   | SIP Trunk Password | Your PBX extension password |

7. Click **Import**

### Option B: Via ElevenLabs API

Use the included script to register programmatically:

```bash
# Set environment variables
export ELEVENLABS_API_KEY="your-api-key"
export SIP_PHONE_NUMBER="+442079460000"
export SIP_PHONE_LABEL="Zadarma VoiceDesk"
export ZADARMA_PBX_EXTENSION="123456-100"
export ZADARMA_PBX_PASSWORD="your-extension-password"
export ELEVENLABS_AGENT_ID="your-agent-id"  # Optional: assign to agent

# Run registration script
python -m agent.register_sip_number
```

Or via curl:

```bash
curl -X POST "https://api.elevenlabs.io/v1/convai/phone-numbers" \
  -H "xi-api-key: $ELEVENLABS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "provider": "sip_trunk",
    "phone_number": "+442079460000",
    "label": "Zadarma VoiceDesk",
    "agent_id": "your-agent-id",
    "inbound_trunk_config": {
      "media_encryption": "disabled"
    },
    "outbound_trunk_config": {
      "address": "pbx.zadarma.com",
      "transport": "tcp",
      "media_encryption": "disabled",
      "credentials": {
        "username": "123456-100",
        "password": "your-extension-password"
      }
    }
  }'
```

## Step 4: Assign Agent to Phone Number

1. In ElevenLabs, go to **Conversational AI → Phone Numbers**
2. Click your imported number
3. Click **Assign Agent** and select your VoiceDesk agent

## Step 5: Configure Call Forwarding in Zadarma

Route incoming calls from your Zadarma number to ElevenLabs:

1. In Zadarma, go to **My PBX → Extensions**
2. Select the extension that should forward to ElevenLabs
3. Next to **Call forwarding and voicemail**, click **Enable**
4. Set the forwarding condition (e.g., **Always active**)
5. Set **Call forwarding for** to **External server (SIP URI)**
6. Enter the SIP URI:

   ```
   +442079460000@sip.rtc.elevenlabs.io:5060;transport=tcp
   ```

   > **Important:** Replace `+442079460000` with your actual phone number in E.164 format.

7. Click **Save**

### Alternative: Direct Number Forwarding (Without PBX)

If you're not using the Zadarma PBX:

1. Go to **Settings → Virtual phone numbers**
2. Click the gear icon (⚙) next to your number
3. Open the **External Server** tab
4. Enable **External Server (SIP URI)**
5. Enter: `+442079460000@sip.rtc.elevenlabs.io:5060;transport=tcp`
6. Click **Save**

## Step 6: Configure Incoming Call Routing (PBX)

Ensure calls to your public number reach the forwarding extension:

1. Go to **My PBX → Incoming calls and voice menu**
2. Create or edit the scenario for your number
3. Route calls to the extension configured in Step 5

## Step 7: Test the Integration

1. Call your Zadarma number from a mobile phone
2. You should hear the ElevenLabs agent answer
3. Test a few commands:
   - "What appointments are available?"
   - "I'd like to book an appointment"
   - "Can I speak to someone?"

### Troubleshooting

| Issue | Solution |
|-------|----------|
| Call doesn't connect | Verify SIP URI format matches your phone number exactly |
| One-way audio | Check firewall allows UDP for RTP (ports 10000-60000) |
| Authentication errors | Verify PBX extension credentials in outbound config |
| No audio | Ensure media encryption is `Disabled` on both sides |

## Call Transfer from Agent

The ElevenLabs agent can transfer calls to humans using SIP REFER:

1. In ElevenLabs, go to your agent configuration
2. Enable **Transfer to number**
3. Add a **Human Transfer Rule**:

   | Field | Value |
   |-------|-------|
   | Transfer type | `SIP REFER` |
   | Destination type | `Phone number` |
   | Phone Number | Staff number in E.164 format |
   | Condition | When to transfer (e.g., "caller requests human") |

## Environment Variables

Add these to your `.env` file:

```bash
# SIP Trunk / Telephony
SIP_PHONE_NUMBER=+442079460000
SIP_PHONE_LABEL=Zadarma VoiceDesk
ZADARMA_PBX_EXTENSION=123456-100
ZADARMA_PBX_PASSWORD=your-extension-password

# ElevenLabs
ELEVENLABS_API_KEY=your-api-key
ELEVENLABS_AGENT_ID=your-agent-id
ELEVENLABS_WEBHOOK_SECRET=your-webhook-secret
```

## Security Considerations

1. **Webhook Authentication**: Always use HMAC signature verification for the post-call webhook
2. **IP Allowlisting**: Consider restricting inbound SIP to Zadarma's IP ranges
3. **Credentials**: Store PBX credentials securely; never commit to version control
4. **TLS**: While Zadarma uses TCP, ElevenLabs supports TLS (port 5061) for enhanced security if your provider supports it

## Alternative: Twilio Integration

If you prefer Twilio, see the [ElevenLabs Twilio documentation](https://elevenlabs.io/docs/eleven-agents/phone-numbers/telephony/twilio). Twilio requires:

- Twilio Elastic SIP Trunking
- Different webhook configuration
- Additional signature validation (using `twilio` library)

Install the optional Twilio dependency:

```bash
uv sync --extra twilio
```

## Next Steps

- [Configure the VoiceDesk agent](../agent/agent_config.py)
- [Set up webhooks](../app/api/webhooks.py)
- [Review API endpoints](../README.md#api-endpoints)
