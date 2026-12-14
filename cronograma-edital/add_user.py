#!/usr/bin/env python3
"""Cria ou troca a senha de um usuário.

Uso: python3 add_user.py <usuario> "<Nome para exibir>"
A senha é pedida no terminal e guardada só como hash (PBKDF2).
"""
import getpass
import sys

from server import USERS, hash_pw, load, save

if len(sys.argv) < 3:
    sys.exit(__doc__)
username = sys.argv[1].strip().lower()
name = sys.argv[2].strip()
password = getpass.getpass(f"Senha para {username}: ")
if len(password) < 8:
    sys.exit("Use pelo menos 8 caracteres.")
if password != getpass.getpass("Repita a senha: "):
    sys.exit("As senhas não conferem.")
users = load(USERS, {})
users[username] = {"name": name, "hash": hash_pw(password)}
save(USERS, users)
print(f"Usuário {username} salvo em {USERS}.")
