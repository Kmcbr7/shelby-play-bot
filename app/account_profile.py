"""Perfil próprio do administrador; nunca deriva privilégios de dados enviados pelo bot."""
import re
import sqlite3
from fastapi import Depends,HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel,Field
from .db import db,audit
from .security import verify_password,hash_password

class ProfileEdit(BaseModel):
    name:str=Field(min_length=2,max_length=80)
    avatar:str=Field(default='homem1',pattern='^(homem1|mulher1|mulher2|homem2)$')
    email:str=Field(min_length=3,max_length=254)
    current_password:str=Field(default='',max_length=256)

class PasswordEdit(BaseModel):
    current_password:str=Field(min_length=1,max_length=256)
    new_password:str=Field(min_length=12,max_length=256)
    confirm_password:str=Field(min_length=12,max_length=256)

def register(app,require_admin):
    @app.get('/api/profile')
    def profile(s=Depends(require_admin)):
        with db() as c:
            a=c.execute('SELECT display_name,email,totp,avatar FROM admins WHERE id=?',(s['admin_id'],)).fetchone()
            if not a:raise HTTPException(401)
            return JSONResponse({'name':a['display_name'],'email':a['email'],'role':'Master','two_factor_enabled':bool(a['totp']),'avatar':{'robot':'homem1','man':'homem1','woman':'mulher1'}.get(a['avatar'],a['avatar'] if a['avatar'] in {'homem1','mulher1','mulher2','homem2'} else 'homem1')},headers={'Cache-Control':'no-store'})

    @app.put('/api/profile')
    def edit_profile(body:ProfileEdit,s=Depends(require_admin)):
        name=body.name.strip();email=body.email.strip().lower()
        if len(name)<2 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):raise HTTPException(422,'Confira seu nome e e-mail')
        with db() as c:
            a=c.execute('SELECT * FROM admins WHERE id=?',(s['admin_id'],)).fetchone()
            if not a:raise HTTPException(401)
            if email!=a['email'] and not verify_password(body.current_password,a['password']):
                raise HTTPException(403,'Informe sua senha atual para alterar o e-mail de acesso')
            try:c.execute('UPDATE admins SET display_name=?,email=?,avatar=? WHERE id=?',(name,email,body.avatar,s['admin_id']))
            except sqlite3.IntegrityError:raise HTTPException(409,'Este e-mail já está em uso')
            audit(c,str(s['admin_id']),'profile_updated',s['admin_id'])
        return {'ok':True}

    @app.put('/api/profile/password')
    def edit_password(body:PasswordEdit,s=Depends(require_admin)):
        if body.new_password!=body.confirm_password:raise HTTPException(422,'As novas senhas não conferem')
        with db() as c:
            a=c.execute('SELECT password FROM admins WHERE id=?',(s['admin_id'],)).fetchone()
            if not a or not verify_password(body.current_password,a['password']):raise HTTPException(403,'Senha atual inválida')
            c.execute('UPDATE admins SET password=? WHERE id=?',(hash_password(body.new_password),s['admin_id']))
            c.execute('DELETE FROM sessions WHERE admin_id=? AND token!=?',(s['admin_id'],s['token']))
            audit(c,str(s['admin_id']),'profile_password_changed',s['admin_id'])
        return {'ok':True}
