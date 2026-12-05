@EndUserText.label: 'Sample CDS view'
define view entity /IGZ/CDS_SALES
  as select from /IGZ/SALES_HDR as hdr
    inner join /IGZ/SALES_ITEM as item on item.docno = hdr.docno
    left outer join I_BusinessPartner as bp on bp.BusinessPartner = hdr.partner
    association [0..1] to /IGZ/CDS_TEXT as _Text on _Text.docno = hdr.docno
{
  key hdr.docno as SalesDoc,
      item.itemno as SalesItem,
      bp.BusinessPartnerName
}

extend view /IGZ/CDS_SALES with /IGZ/CDS_SALES_EXT
{
  // extension fields
}
