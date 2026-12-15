import socket
import wave
import argparse
import json
import struct
import time
from datetime import datetime, timezone


def decode_datagram(message):
    if message.startswith(b'AIVA'):
        if len(message) < 16:
            raise ValueError('Truncated capture header')
        _, sequence, rate, samples = struct.unpack('!4I', message[:16])
        if rate != 16000 or samples == 0 or len(message) != 16 + samples * 2:
            raise ValueError('Invalid capture sample count/rate')
        return message[16:], sequence, rate
    if not message or len(message) % 2:
        raise ValueError('Invalid legacy PCM')
    return message, None, None


'''
  Create a UDP socket and bind it to the server's IP:8000.
  Listen for incoming messages and print them to the console.
  Save the audio to a WAV file.
'''
def main(samplerate, channels, *, bind='0.0.0.0', seconds=120, output=None, peer=None):
    # Create a UDP socket
    server_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server_socket.bind((bind, 8000))
    server_socket.settimeout(.2)

    # Create WAV file with parameters
    filename = output or f"{samplerate}_{channels}.wav"
    wav_file = wave.open(filename, "wb")
    wav_file.setnchannels(channels)     # channels parameter
    wav_file.setsampwidth(2)            # 2 bytes per sample (16-bit)
    wav_file.setframerate(samplerate)   # samplerate parameter

    print(f"Start saving audio from 0.0.0.0:8000 to {filename}...")

    trace = open(filename + '.jsonl', 'w', encoding='utf-8')
    deadline = time.monotonic() + seconds
    previous = None
    received = 0
    samples_written = 0
    try:
        while time.monotonic() < deadline:
            # Receive a message from the client
            try:
                message, address = server_socket.recvfrom(8000)
            except socket.timeout:
                continue
            if peer and address[0] != peer:
                continue
            try:
                pcm, sequence, rate = decode_datagram(message)
            except ValueError as error:
                trace.write(json.dumps({'error': str(error)}) + '\n')
                continue
            if rate and (samplerate != rate or channels != 1):
                raise ValueError('AIVA capture requires --samplerate 16000 --channels 1')
            
            # Write PCM data to WAV file
            wav_file.writeframesraw(pcm)
            gap = (sequence - previous - 1) & 0xffffffff if sequence is not None and previous is not None else 0
            trace.write(json.dumps({'utc': datetime.now(timezone.utc).isoformat(),
                'sequence': sequence, 'sequence_gap': gap, 'wav_sample_offset': samples_written,
                'samples': len(pcm) // (2 * channels), 'capture_incomplete': bool(gap)}) + '\n')
            samples_written += len(pcm) // (2 * channels)
            previous = sequence
            received += 1

            # Print length of the message
            # No per-frame console output; this is a capture tap, not playback.
    
    except KeyboardInterrupt:
        print("\nStopping recording...")
    
    finally:
        # Close files and socket
        wav_file.close()
        trace.close()
        server_socket.close()
        print(f"WAV file '{filename}' saved successfully")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='UDP音频数据接收器，保存为WAV文件')
    parser.add_argument('--samplerate', '-s', type=int, default=16000, 
                        help='采样率 (默认: 16000)')
    parser.add_argument('--channels', '-c', type=int, default=2, 
                        help='声道数 (默认: 2)')
    
    parser.add_argument('--bind', default='0.0.0.0')
    parser.add_argument('--seconds', type=int, default=120)
    parser.add_argument('--output')
    parser.add_argument('--peer', help='Only accept this ESP32 LAN IP')
    args = parser.parse_args()
    if not 1 <= args.seconds <= 7200:
        parser.error('Capture duration must be 1..7200 seconds')
    main(args.samplerate, args.channels, bind=args.bind, seconds=args.seconds,
         output=args.output, peer=args.peer)
