package com.devpilot.control.resource;

import java.util.*;
import java.nio.charset.StandardCharsets;
import jakarta.servlet.http.HttpServletRequest;
import com.devpilot.control.security.*;
import tools.jackson.databind.json.JsonMapper;

public final class ResourceInput {
    public static final JsonMapper JSON=JsonMapper.builder().build();
    private ResourceInput() {}
    @SuppressWarnings("unchecked")
    public static Map<String,Object> read(HttpServletRequest request,String... fields) throws java.io.IOException {
        return read(request,262144,fields);
    }
    @SuppressWarnings("unchecked")
    public static Map<String,Object> read(HttpServletRequest request,int maxBytes,String... fields) throws java.io.IOException {
        byte[] raw=request.getInputStream().readNBytes(maxBytes+1);
        if(raw.length>maxBytes) throw new ApiException(413,"TOO_LARGE");
        try {
            var node=JSON.readTree(raw);
            if(!node.isObject()) throw new ApiException(422,"INVALID_INPUT");
            Map<String,Object> input=JSON.convertValue(node,Map.class);
            if(!Set.of(fields).containsAll(input.keySet())) throw new ApiException(422,"UNKNOWN_FIELD");
            return input;
        } catch(ApiException e) { throw e; }
        catch(Exception e) { throw new ApiException(400,"INVALID_JSON"); }
    }
    public static String text(Map<String,Object> input,String key,int maximum) {
        Object value=input.get(key);
        if(!(value instanceof String s) || s.isBlank() || s.length()>maximum ||
            s.codePoints().anyMatch(c->c>=0xD800 && c<=0xDFFF) || s.indexOf('\0')>=0) throw new ApiException(422,"INVALID_"+key.toUpperCase(Locale.ROOT));
        return s;
    }
    public static long number(Map<String,Object> input,String key,long min,long max) {
        Object value=input.get(key);
        if(!(value instanceof Integer || value instanceof Long) || ((Number)value).longValue()<min || ((Number)value).longValue()>max)
            throw new ApiException(422,"INVALID_"+key.toUpperCase(Locale.ROOT));
        return ((Number)value).longValue();
    }
    public static void page(int limit,int offset) {
        if(limit<1||limit>100||offset<0) throw new ApiException(422,"INVALID_PAGE");
    }
    public static void filename(String name) {
        String stem=name.split("\\.",2)[0].toUpperCase(Locale.ROOT);
        if(name.length()>128 || name.getBytes(StandardCharsets.UTF_8).length>240 || name.startsWith(".") ||
            name.endsWith(".") || name.endsWith(" ") || name.matches(".*[\\x00-\\x1f<>:\"/\\\\|?*].*") ||
            stem.matches("CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]") ||
            !name.toLowerCase(Locale.ROOT).matches(".*\\.(md|txt|py|java|ts|tsx|js|jsx|go|rs|c|cpp|h|sql|yaml|yml|json)"))
            throw new ApiException(422,"INVALID_FILENAME");
    }
    public static String fingerprint(Map<String,Object> input) { return CredentialService.hash(JSON.writeValueAsString(new TreeMap<>(input))); }
    public static String id(String prefix) { return prefix+"-"+UUID.randomUUID(); }
}
