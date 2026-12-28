"""Catálogo de produtos digitais da Shelby Systems."""
import time
from typing import Literal
from fastapi import HTTPException, Depends
from pydantic import BaseModel, Field
from .db import db, audit
from .security import encrypt

CATEGORIES = {'bases_apps','ready_flows','courses_ebooks','ai_prompts','scripts'}

class ProductEdit(BaseModel):
    category: str
    name: str = Field(min_length=2,max_length=120)
    description: str = Field(default='',max_length=3000)
    price: int = Field(default=0,ge=0,le=100000000)
    product_type: Literal['free','paid'] = 'paid'
    image_url: str = Field(default='',max_length=1000)
    link_url: str = Field(default='',max_length=1000)
    delivery_mode: Literal['manual','automatic'] = 'manual'
    delivery_content: str = Field(default='',max_length=20000)
    active: bool = True

def _url(value):
    from urllib.parse import urlparse
    if value:
        p=urlparse(value)
        if p.scheme!='https' or not p.hostname:
            raise HTTPException(400,'Use um link HTTPS válido.')

def register(app, require_admin):
    @app.get('/api/products')
    def list_products(s=Depends(require_admin)):
        with db() as c:
            rows=c.execute('SELECT id,category,name,description,price,product_type,image_url,link_url,delivery_mode,active,created,CASE WHEN delivery_content<>"" THEN 1 ELSE 0 END AS has_delivery_content FROM products ORDER BY category,name,id').fetchall()
            return [dict(r) for r in rows]

    @app.post('/api/products')
    def create_product(body: ProductEdit,s=Depends(require_admin)):
        if body.category not in CATEGORIES: raise HTTPException(422,'Categoria inválida.')
        if body.product_type=='free' and body.price!=0: raise HTTPException(422,'Produto gratuito deve ter preço zero.')
        if body.product_type=='paid' and body.delivery_mode=='automatic' and not (body.delivery_content.strip() or body.link_url.strip()): raise HTTPException(422,'Para entrega automática, cadastre o conteúdo ou link de acesso.')
        _url(body.image_url); _url(body.link_url)
        with db() as c:
            value=encrypt(body.delivery_content) if body.delivery_content.strip() else ''
            c.execute('INSERT INTO products(category,name,description,price,product_type,image_url,link_url,delivery_mode,delivery_content,active,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(body.category,body.name,body.description,body.price,body.product_type,body.image_url,body.link_url,body.delivery_mode,value,int(body.active),time.time()))
            audit(c,str(s['admin_id']),'product_created',body.name)
        return {'ok':True}

    @app.put('/api/products/{product_id}')
    def update_product(product_id:int,body:ProductEdit,s=Depends(require_admin)):
        if body.category not in CATEGORIES: raise HTTPException(422,'Categoria inválida.')
        if body.product_type=='free' and body.price!=0: raise HTTPException(422,'Produto gratuito deve ter preço zero.')
        _url(body.image_url); _url(body.link_url)
        with db() as c:
            existing=c.execute('SELECT delivery_content FROM products WHERE id=?',(product_id,)).fetchone()
            if not existing: raise HTTPException(404,'Produto não encontrado.')
            if body.product_type=='paid' and body.delivery_mode=='automatic' and not (body.delivery_content.strip() or body.link_url.strip() or existing['delivery_content']): raise HTTPException(422,'Para entrega automática, cadastre o conteúdo ou link de acesso.')
            value=encrypt(body.delivery_content) if body.delivery_content.strip() else None
            c.execute('UPDATE products SET category=?,name=?,description=?,price=?,product_type=?,image_url=?,link_url=?,delivery_mode=?,delivery_content=coalesce(?,delivery_content),active=? WHERE id=?',(body.category,body.name,body.description,body.price,body.product_type,body.image_url,body.link_url,body.delivery_mode,value,int(body.active),product_id))
            audit(c,str(s['admin_id']),'product_updated',body.name)
        return {'ok':True}
