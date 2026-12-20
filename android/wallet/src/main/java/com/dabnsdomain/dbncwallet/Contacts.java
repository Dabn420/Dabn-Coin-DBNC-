package com.dabnsdomain.dbncwallet;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** The address book: names for addresses the user sends to. Kept only on this phone. */
final class Contacts {
    static final class Contact {
        final String name, address;
        Contact(String name, String address) {
            this.name = name;
            this.address = address;
        }
    }

    private Contacts() {}

    private static SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences("dbnc_contacts", Context.MODE_PRIVATE);
    }

    static List<Contact> all(Context ctx) {
        List<Contact> out = new ArrayList<>();
        try {
            JSONArray a = new JSONArray(prefs(ctx).getString("list", "[]"));
            for (int i = 0; i < a.length(); i++) {
                JSONObject o = a.getJSONObject(i);
                out.add(new Contact(o.getString("name"), o.getString("address")));
            }
        } catch (Exception ignored) {
        }
        out.sort((x, y) -> x.name.compareToIgnoreCase(y.name));
        return out;
    }

    private static void store(Context ctx, List<Contact> list) {
        JSONArray a = new JSONArray();
        try {
            for (Contact c : list) a.put(new JSONObject().put("name", c.name).put("address", c.address));
        } catch (Exception ignored) {
        }
        prefs(ctx).edit().putString("list", a.toString()).apply();
    }

    /** Adds a contact, or renames it if the address is already saved. */
    static void put(Context ctx, String name, String address) {
        List<Contact> list = all(ctx);
        list.removeIf(c -> c.address.equals(address));
        list.add(new Contact(name, address));
        store(ctx, list);
    }

    static void remove(Context ctx, String address) {
        List<Contact> list = all(ctx);
        list.removeIf(c -> c.address.equals(address));
        store(ctx, list);
    }

    /** The saved name for an address, or null. */
    static String nameFor(Context ctx, String address) {
        if (address == null) return null;
        for (Contact c : all(ctx)) if (c.address.equals(address)) return c.name;
        return null;
    }
}
