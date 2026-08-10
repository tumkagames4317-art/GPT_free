#!/usr/bin/env python3
import zipfile
import struct
import sys
from pathlib import Path

def read_string_pool(data):
    """Read Android string pool from binary data"""
    # Check header
    if len(data) < 28:
        return None
    
    header_type = struct.unpack('<H', data[0:2])[0]
    header_header_size = struct.unpack('<H', data[2:4])[0]
    header_size = struct.unpack('<I', data[4:8])[0]
    
    if header_type != 0x0001:  # RES_STRING_POOL_TYPE
        return None
    
    string_count = struct.unpack('<I', data[8:12])[0]
    style_count = struct.unpack('<I', data[12:16])[0]
    flags = struct.unpack('<I', data[16:20])[0]
    strings_start = struct.unpack('<I', data[20:24])[0]
    styles_start = struct.unpack('<I', data[24:28])[0]
    
    is_utf8 = (flags & (1 << 8)) != 0
    
    string_offsets = []
    offset = header_header_size
    for i in range(string_count):
        string_offset = struct.unpack('<I', data[offset:offset+4])[0]
        string_offsets.append(string_offset)
        offset += 4
    
    strings = []
    for i, off in enumerate(string_offsets):
        str_offset = header_header_size + off
        if is_utf8:
            # UTF-8 format
            skip = data[str_offset]
            if skip & 0x80:
                skip = ((skip & 0x7F) << 8) | data[str_offset + 1]
                str_offset += 2
            else:
                str_offset += 1
            
            length = data[str_offset]
            if length & 0x80:
                length = ((length & 0x7F) << 8) | data[str_offset + 1]
                str_offset += 2
            else:
                str_offset += 1
            
            # Find null terminator
            end = data.find(b'\x00', str_offset)
            if end == -1:
                end = min(str_offset + 256, len(data))
            try:
                s = data[str_offset:end].decode('utf-8')
            except:
                s = ""
        else:
            # UTF-16 format
            length = struct.unpack('<H', data[str_offset:str_offset+2])[0]
            if length & 0x8000:
                length = ((length & 0x7FFF) << 16) | struct.unpack('<H', data[str_offset+2:str_offset+4])[0]
                str_offset += 4
            else:
                str_offset += 2
            
            end = str_offset + length * 2
            try:
                s = data[str_offset:end].decode('utf-16-le').rstrip('\x00')
            except:
                s = ""
        
        strings.append(s)
    
    return strings, string_offsets, header_header_size, header_size, flags, strings_start, styles_start, is_utf8

def write_string_at_offset(data, strings, string_offsets, idx, new_value, is_utf8):
    """Replace string at given index with new value"""
    old_value = strings[idx]
    print(f"Replacing string {idx}: '{old_value}' -> '{new_value}'")
    
    # For simplicity, we'll just do a binary search and replace
    # This works if the new string has same length or we pad it
    if is_utf8:
        old_bytes = old_value.encode('utf-8') + b'\x00'
        new_bytes = new_value.encode('utf-8') + b'\x00'
    else:
        old_bytes = (old_value + '\x00').encode('utf-16-le')
        new_bytes = (new_value + '\x00').encode('utf-16-le')
    
    # Find all occurrences of old string and replace first one
    pos = data.find(old_bytes)
    if pos == -1:
        print(f"Warning: Could not find '{old_value}' in binary data")
        return data
    
    # Pad new_bytes to match old_bytes length if needed
    if len(new_bytes) < len(old_bytes):
        if is_utf8:
            new_bytes = new_bytes[:-1] + b'\x00' * (len(old_bytes) - len(new_bytes) + 1)
        else:
            new_bytes = new_bytes[:-2] + b'\x00\x00' * ((len(old_bytes) - len(new_bytes)) // 2 + 1)
    elif len(new_bytes) > len(old_bytes):
        print(f"Warning: New string longer than old, truncating")
        new_bytes = new_bytes[:len(old_bytes)]
    
    return data[:pos] + new_bytes + data[pos + len(old_bytes):]

def change_package_name(apk_path, output_path, old_package, new_package):
    """Change package name in APK's resources.arsc and AndroidManifest.xml"""
    print(f"Processing {apk_path}")
    print(f"Changing package: {old_package} -> {new_package}")
    
    with zipfile.ZipFile(apk_path, 'r') as zin:
        # List all files
        names = zin.namelist()
        
        # Find resources.arsc
        if 'resources.arsc' not in names:
            print("Error: resources.arsc not found in APK")
            return False
        
        # Read resources.arsc
        arsc_data = bytearray(zin.read('resources.arsc'))
        
        # The package name appears multiple times in resources.arsc
        # We need to find and replace all occurrences
        
        # Convert to bytes for searching
        arsc_bytes = bytes(arsc_data)
        
        # Search for old package name (as UTF-16LE since that's what Android uses)
        old_pkg_utf16 = (old_package + '\x00').encode('utf-16-le')
        new_pkg_utf16 = (new_package + '\x00').encode('utf-16-le')
        
        # Find occurrences
        positions = []
        pos = 0
        while True:
            pos = arsc_bytes.find(old_pkg_utf16, pos)
            if pos == -1:
                break
            positions.append(pos)
            pos += 2
        
        print(f"Found {len(positions)} occurrences of package name in resources.arsc")
        
        # Replace all occurrences (padding to keep same size)
        max_len = len(old_pkg_utf16)
        new_pkg_padded = new_pkg_utf16[:max_len]
        if len(new_pkg_padded) < max_len:
            new_pkg_padded = new_pkg_padded + b'\x00' * (max_len - len(new_pkg_padded))
        
        for p in positions:
            arsc_data[p:p+len(new_pkg_padded)] = new_pkg_padded
        
        # Also check AndroidManifest.xml if it exists
        manifest_data = None
        if 'AndroidManifest.xml' in names:
            manifest_data = bytearray(zin.read('AndroidManifest.xml'))
            manifest_bytes = bytes(manifest_data)
            
            # Try to find and replace in manifest too
            manifest_positions = []
            pos = 0
            while True:
                pos = manifest_bytes.find(old_pkg_utf16, pos)
                if pos == -1:
                    break
                manifest_positions.append(pos)
                pos += 2
            
            print(f"Found {len(manifest_positions)} occurrences in AndroidManifest.xml")
            
            for p in manifest_positions:
                manifest_data[p:p+len(new_pkg_padded)] = new_pkg_padded
        
        # Create new APK
        with zipfile.ZipFile(output_path, 'w', compression=zipfile.ZIP_DEFLATED) as zout:
            for name in names:
                if name == 'resources.arsc':
                    zout.writestr(name, bytes(arsc_data))
                elif name == 'AndroidManifest.xml' and manifest_data:
                    zout.writestr(name, bytes(manifest_data))
                else:
                    zout.writestr(name, zin.read(name))
    
    print(f"Output written to {output_path}")
    return True

if __name__ == '__main__':
    apk_file = '/workspace/merged.apk'
    output_file = '/workspace/renamed.apk'
    old_pkg = 'com.openai.chatgpt'
    new_pkg = 'com.example.myapp'
    
    success = change_package_name(apk_file, output_file, old_pkg, new_pkg)
    sys.exit(0 if success else 1)
